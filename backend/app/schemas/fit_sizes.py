"""Explicit user-provided sizes; no inferred size defaults."""
from pydantic import BaseModel, Field, ConfigDict, field_validator
from ..services.shop_sizes import SHOP_OPTIONS, valid_shop_label


class ShopSizePreferences(BaseModel):
  shop_sizes: dict[str, dict[str, str]] | None = None

  @field_validator('shop_sizes')
  @classmethod
  def validate_shop_sizes(cls, value):
    for source, slots in (value or {}).items():
      if source not in SHOP_OPTIONS or not slots or not all(
          valid_shop_label(source, slot, label) for slot, label in slots.items()):
        raise ValueError('Неизвестный магазин, категория или маркировка размера')
    return value


class SizeSelection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    value: str | None = Field(default=None, max_length=16)
    system: str | None = Field(default=None, pattern='^(RU|EU|US|UK|LETTER|WAIST)$')


class FitSizesInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    top: SizeSelection | None = None
    bottom: SizeSelection | None = None
    one_piece: SizeSelection | None = None
    shoes: SizeSelection | None = None


class BodyMeasurementsInput(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    foot_length_cm: float | None = Field(default=None, ge=15, le=40, strict=True)
    chest_cm: float | None = Field(default=None, ge=30, le=250, strict=True)
    waist_cm: float | None = Field(default=None, ge=30, le=250, strict=True)
    hips_cm: float | None = Field(default=None, ge=30, le=250, strict=True)
    inseam_cm: float | None = Field(default=None, ge=20, le=150)
