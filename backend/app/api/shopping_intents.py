from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from .deps import auth_scheme, get_db, user_from_token
from ..schemas.shopping_intent import IntentCreateRequest, IntentRefineRequest, IntentOutfitReplace, IntentOutfitAction, IntentFeedbackRequest, IntentCloseRequest
from ..services.activation_service import require_warm_feed
from ..services import shopping_intent_service as service

router = APIRouter(prefix='/shopping-intents', tags=['shopping-intents'])


def _execute(db, user, operation, *, remember=False):
    require_warm_feed(db, user)
    try:
        intent = operation()
        result = (service.intent_response(db, user, intent, remember=True) if remember else
            service.issued_intent_response(db, user, intent))
        db.commit()
        return result
    except service.IntentError as error:
        db.rollback()
        raise HTTPException(status_code=error.status, detail=str(error), headers=error.headers) from error


@router.post('')
def create(payload: IntentCreateRequest, db: Session = Depends(get_db),
           credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme)):
    user = user_from_token(credentials, db)
    from ..services.intent_session import build_intent_response
    user_id, bind = user.id, db.get_bind()
    if db.new or db.dirty or db.deleted:
        raise RuntimeError('Intent create request cannot own uncommitted writes')
    db.close()
    return build_intent_response(bind, user_id, **payload.model_dump())


@router.get('')
def history(db: Session = Depends(get_db),
            credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme)):
    from datetime import datetime, timezone
    from sqlalchemy import select
    from ..models import ShoppingIntent
    user = user_from_token(credentials, db)
    require_warm_feed(db, user)
    now = datetime.now(timezone.utc)
    rows = db.scalars(select(ShoppingIntent).where(ShoppingIntent.user_id == user.id)
                      .order_by(ShoppingIntent.updated_at.desc(), ShoppingIntent.id.desc()).limit(30))
    return [{'id': row.id, 'text': row.free_text, 'updated_at': service._utc(row.updated_at).isoformat(),
             'active': bool(row.active and service._utc(row.expires_at) > now),
             'source_outfit_id': (row.context_json or {}).get('source_outfit_id'),
             'saved_product_id': (row.context_json or {}).get('saved_product_id'),
             'pending': service.generation_pending(row)} for row in rows]


@router.post('/{intent_id}/alternatives')
def alternatives(intent_id: str, payload: IntentOutfitAction, db: Session = Depends(get_db),
                 credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme)):
    return _independent_mutation(db, user_from_token(credentials, db), intent_id,
                                 operation='alternatives', expected_version=payload.expected_version)


@router.post('/{intent_id}/outfits/{outfit_id}/pin')
def pin(intent_id: str, outfit_id: str, payload: IntentOutfitReplace, db: Session = Depends(get_db),
        credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme)):
    return _independent_mutation(db, user_from_token(credentials, db), intent_id,
                                 operation='pin', outfit_id=outfit_id, **payload.model_dump())


@router.get('/{intent_id}')
def read(intent_id: str, db: Session = Depends(get_db),
         credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme)):
    user = user_from_token(credentials, db)
    return _execute(db, user, lambda: service.get_intent(db, user, intent_id))


@router.post('/{intent_id}/refine')
def refine(intent_id: str, payload: IntentRefineRequest, db: Session = Depends(get_db),
           credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme)):
    user = user_from_token(credentials, db)
    return _independent_mutation(db, user, intent_id, operation='refine', **payload.model_dump())


@router.post('/{intent_id}/outfits/{outfit_id}/replace')
def replace_outfit(intent_id: str, outfit_id: str, payload: IntentOutfitReplace,
                   db: Session = Depends(get_db), credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme)):
    user = user_from_token(credentials, db)
    return _independent_mutation(db, user, intent_id, operation='replace', outfit_id=outfit_id, **payload.model_dump())


def _independent_mutation(db, user, intent_id, **options):
    from ..services.intent_mutation_session import build_mutation_response
    user_id, bind = user.id, db.get_bind()
    if db.new or db.dirty or db.deleted:
        raise RuntimeError('Intent mutation request cannot own uncommitted writes')
    db.close()
    try:
        return build_mutation_response(bind, user_id, intent_id, **options)
    except HTTPException as error:
        from ..services.intent_mutation_session import NO_REPLACEMENT_MESSAGE
        if options['operation'] == 'replace' and error.status_code == 400 and error.detail == NO_REPLACEMENT_MESSAGE:
            # Count valid exhausted requests separately, after the read-only
            # ranking transaction. The old task version stays untouched.
            from ..services.intent_metrics import emit
            from sqlalchemy.exc import SQLAlchemyError
            try:
                with Session(bind) as metrics:
                    emit(metrics, user_id, 'no_replacement', intent_id=intent_id,
                         version=options['expected_version'], outfit_id=options['outfit_id'], action=options['slot'])
                    metrics.commit()
            except SQLAlchemyError:
                import logging
                logging.getLogger(__name__).warning('Unavailable replacement metric write failed')
        raise


@router.post('/{intent_id}/outfits/{outfit_id}/save')
def save_outfit(intent_id: str, outfit_id: str, payload: IntentOutfitAction,
                db: Session = Depends(get_db), credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme)):
    user = user_from_token(credentials, db)
    require_warm_feed(db, user)
    try:
        result = service.save_intent_outfit(db, user, intent_id, outfit_id, **payload.model_dump())
        db.commit()
        return result
    except service.IntentError as error:
        db.rollback()
        raise HTTPException(status_code=error.status, detail=str(error), headers=error.headers) from error


@router.post('/{intent_id}/feedback')
def feedback(intent_id: str, payload: IntentFeedbackRequest,
             db: Session = Depends(get_db), credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme)):
    user = user_from_token(credentials, db)
    return _independent_mutation(db, user, intent_id, operation='feedback', **payload.model_dump())


@router.post('/{intent_id}/close')
def close(intent_id: str, payload: IntentCloseRequest, db: Session = Depends(get_db),
          credentials: HTTPAuthorizationCredentials | None = Depends(auth_scheme)):
    user=user_from_token(credentials,db)
    try:
        result=service.close_intent(db,user,intent_id,**payload.model_dump())
        db.commit()
        return result
    except service.IntentError as error:
        db.rollback()
        raise HTTPException(status_code=error.status,detail=str(error), headers=error.headers) from error
