# Подбор по меркам в женском каталоге Modish

**Исходная проверка.** [Последующие исправления для 6 208 предложений и повторная проверка](model-size-audit.md) обновляют приведённые ниже результаты и ограничения.

Проверка 29 декабря 2026 года по локальной версии кода и агрегатам рабочего каталога. [Базовые правила и первые семь брендов](measurement-sizes.md). Настройки MFI и подбор цветовых сочетаний не менялись.

## Что увидит покупатель

Достаточно ввести мерки один раз. В ленте, при первом выборе вещей и в образах применяется одно правило допуска по размеру. Для верха и верхней одежды нужен обхват груди, для низа нужны талия и бёдра, для платья нужны все три мерки, для обуви нужна длина большей стопы без запаса.

При обхвате груди 92 см для верха Monari расчёт даёт 44, для Rabe даёт 46. Для стопы 24,1 см у Donna D’Oro артикул 194695 даёт 37, артикул 200438 даёт 38, артикул 200281 даёт 39. Каждая оценка действительна только для доступного варианта товара. Посадка зависит также от кроя, полноты, материала и предпочтений человека.

Поле `estimated_size` сохраняет написание маркировки из каталога, включая десятичную запятую. В персональной карточке есть пояснение `size_notice`. Поле `size_basis` обозначает основание оценки.

| Значение | Как получен размер |
|---|---|
| `insole` | Опубликована длина стельки конкретной модели. Расчёт оставляет от 5 до 10 мм свободного места. |
| `brand` | Использована таблица производителя или таблица магазина, опубликованная для бренда. На другую модель того же бренда она переносится приблизительно. |
| `reference` | Применён общий ориентир. В карточке есть пометка «По общей сетке» и предложение сверить размер перед покупкой. |

## Проверка на каталоге

Единица подсчёта — предложение, включая варианты одной модели. Удаление дублей, ранжирование, предпочтения и совместимость комплекта ещё не применялись. Объём пула не предсказывает длину ленты или количество готовых образов.

1. В режиме только чтения отобраны 50 566 предложений женского каталога по признакам доступности и свежести. В срезе 63 бренда и 70 сочетаний бренда с группой «одежда» или «обувь».
2. Проверены ограничения источников, категории, цена от 300 до 25 000 ₽, соответствие пола, качество карточки и прочие условия допуска. Проверка размера выполнялась отдельно. Из 47 137 оставшихся предложений 154 исключены из-за нулевого остатка Shopping Live при общей отметке о наличии.
3. Для 46 983 предложений локально проверены сгруппированные поля размеров, доступность вариантов и идентификаторы известных моделей. Использованы контрольные мерки из строк таблиц и длины стопы с шагом 1 мм. Мерки реальных пользователей не запрашивались.
4. Для 46 851 предложения (99,72 %) нашёлся хотя бы один тестовый набор мерок. По таблицам для брендов прошли 40 588 вариантов, по стелькам 187, по общему ориентиру 6 076. В каждом из 70 сочетаний есть прошедшие варианты. Это проверка достижимости по размеру, точность посадки можно проверить только примеркой.

| Грудь, талия, бёдра и стопа, см | До расширения | Теперь | Из них по общему ориентиру | Бренды |
|---|---:|---:|---:|---:|
| 92 / 72 / 100 / 24,1 | 2 726 | 6 439 | 892 | 55 |
| 100 / 82 / 108 / 25 | 2 290 | 7 174 | 821 | 58 |
| 112 / 94 / 120 / 26 | 22 | 3 468 | 907 | 49 |

Столбец «До расширения» рассчитан на том же срезе для трёх прежних марок одежды без числовой пары BAON и четырёх марок обуви. Для первого профиля сейчас доступны 2 523 варианта верха, 1 206 вариантов низа, 852 верхних слоя, 706 платьев и 1 152 варианта обуви.

### 132 предложения без подтверждённой строки

| Бренд | Маркировка | Число |
|---|---|---:|
| Serginnetti | 56 | 83 |
| Bluebeery | 58 | 15 |
| Barbara Lebek | 58, низ, спорное значение бёдер | 13 |
| Glenfield | 56 | 6 |
| UNQ | 56 | 4 |
| PAIS | 38 | 4 |
| Mitica Luna | 38 и 40 | 4 |
| Pais Verde | 38 | 2 |
| Suave | 36, артикул 201906 без обмера в этом размере | 1 |

## Границы расчёта

- Данные [BAON](https://baon.ru/index/sizes/) применяются к джинсам и шортам с основной числовой маркировкой 25–32. Вариант `31|48` означает одну позицию. Пара должна совпасть с выгрузкой и исходным размером. [Сохранённые данные](baon-official-size-chart-evidence-20261010.json).
- В Shopping Live для одежды используются российская колонка и отдельно буквы. Для числовой точки без интервала допуск приложения составляет 2 см. На общей границе выбирается больший размер. Все необходимые мерки должны попасть в одну строку. Для спорных значений Bulmer и Barbara Lebek соответствующая мерка недоступна.
- У Eiszeit, Fabretti, Maria Bellentani, Peruzzi, Lia Berti, Donna D’Oro и артикула 203463 Monari числовая маркировка проверяется по общей таблице магазина 42–60. Для буквенных вариантов Lia Berti и Donna D’Oro есть отдельные интервалы.
- Для обуви сначала проверяются бренд и первые шесть цифр девятизначного идентификатора варианта Shopping Live. При наличии обмеров артикула несовместимая длина исключает модель. Без обмеров используются таблицы Ara, Caprice, Tamaris, Marco Tozzi и [Peter Kaiser](https://en.peter-kaiser.com/p/ballerina-black-72140-022-2020010144/) по строке длины стопы.
- Для остальных 17 рассмотренных обувных брендов без обмеров конкретной модели используется ориентир для целых размеров по [ISO 19407:2023, таблица 2, EUR → Mondopoint](https://cdn.standards.iteh.ai/sist-preview/83106/d07404c4034c4b9495d8cc6dee3c5c48/ISO-19407-2023.pdf#page=10). Приложение берёт первую длину, не меньшую длины стопы. Система исходной маркировки магазина не подтверждена. Общий ориентир не меняет систему размера товара в базе.
- Подходящий размер должен присутствовать в выгрузке с непротиворечивыми полями. Для Shopping Live проверяется положительный остаток. При отсутствии размера соседний вариант не предлагается.

## Источники Shopping Live

В карточке одежды использована «Таблица размеров», для обуви проверены характеристики и обмеры изделия. В таблицах ниже приведены проверенные примеры. Другие коллекции могут отличаться. Сами интервалы и исключения хранятся в [модуле таблиц](../../backend/app/services/shoppinglive_charts.py).

### Индивидуальные таблицы одежды

| Бренд | Примеры карточек Shopping Live |
|---|---|
| Monari | [214399](https://www.shoppinglive.ru/p/svitshot-iz-elastichnogo-modala-214399), [221057](https://www.shoppinglive.ru/p/pulover-s-hlopkom-v-sostave-221057), [199694](https://www.shoppinglive.ru/p/kardigan-s-sherstyu-i-viskozoy-v-sostave-199694) |
| Monari, особая таблица | [203463](https://www.shoppinglive.ru/p/bryuki-zauzhennogo-kroya-s-applikatsiey-termokleevymi-straza-203463) |
| Rabe | [214825](https://www.shoppinglive.ru/p/kombinirovannaya-kurtka-s-rombovidnoy-stezhkoy-i-trikotazhny-214825), [214841](https://www.shoppinglive.ru/p/vyazanyy-dzhemper-s-polosatym-uzorom-i-mertsayuschimi-straza-214841) |
| Bulmer | [214293](https://www.shoppinglive.ru/p/trikotazhnye-bryuki-s-zastrochennymi-strelkami-i-elastichnym-214293), [214271](https://www.shoppinglive.ru/p/bluzka-v-kletku-iz-viskozy-i-rayona-214271) |
| Barbara Lebek | [212186](https://www.shoppinglive.ru/p/steganoe-palto-s-ekopuhom-i-vodoottalkivayuschey-propitkoy-212186), [212258](https://www.shoppinglive.ru/p/bryuki-iz-skuby-s-lampasami-iz-termostraz-212258) |
| Olsen | [204849](https://www.shoppinglive.ru/p/bluzka-clara-s-dekorativnoy-metallicheskoy-peremychkoy-i-abs-204849) |
| LeComte | [202958](https://www.shoppinglive.ru/p/bluzka-iz-naturalnogo-hlopka-s-azhurnoy-vyshivkoy-i-zavyazka-202958) |
| Doris Streich | [215463](https://www.shoppinglive.ru/p/svitshot-iz-fakturnoy-tkani-215463) |
| Fiora Blue | [176638](https://www.shoppinglive.ru/p/bluzka-v-polosku-s-kruzhevnym-dekorom-176638) |
| frapp | [215260](https://www.shoppinglive.ru/p/velvetovye-bryuki-shirokogo-kroya-s-elastichnym-poyasom-215260) |
| Via Appia Due | [204613](https://www.shoppinglive.ru/p/pulover-azhurnoy-vyazki-s-rukavami-letuchaya-mysh-204613) |
| Bianca | [216249](https://www.shoppinglive.ru/p/hlopkovyy-longsliv-s-blestyaschim-printom-i-dekorom-strazami-216249) |
| Smashed Lemon | [216952](https://www.shoppinglive.ru/p/yubka-iz-ekokozhi-s-hlopkovoy-osnovoy-216952) |
| Frieda & Freddies | [217224](https://www.shoppinglive.ru/p/steganaya-kurtka-s-napolnitelem-termolayt-s-kapyushonom-217224) |
| Glenfield | [210803](https://www.shoppinglive.ru/p/kurtka-s-printom-v-vide-tsepey-i-kapyushonom-210803) |
| Bluebeery | [216320](https://www.shoppinglive.ru/p/longsliv-iz-elastichnoy-viskozy-216320), [216323](https://www.shoppinglive.ru/p/longsliv-iz-elastichnoy-viskozy-216323) |
| MAT Fashion | [196967](https://www.shoppinglive.ru/p/bryuki-iz-mertsayuschey-tkani-s-leopardovym-printom-i-lampas-196967) |
| Riani | [198511](https://www.shoppinglive.ru/p/plate-rubashka-iz-viskoznogo-zhorzheta-so-zmeinym-printom-198511) |
| SANI BLU | [202168](https://www.shoppinglive.ru/p/pryamoe-plate-iz-elastichnoy-viskozy-s-v-obraznym-vyrezom-202168) |
| District | [214538](https://www.shoppinglive.ru/p/kurtka-iz-vodoottalkivayuschego-materiala-so-semnym-kapyusho-214538) |
| Milestone | [192356](https://www.shoppinglive.ru/p/parka-s-vorotnikom-stoykoy-i-kuliskoy-po-talii-192356) |
| UNQ | [191807](https://www.shoppinglive.ru/p/bryuki-shirokogo-kroya-s-bokovymi-karmanami-i-zaschipami-191807), [196554](https://www.shoppinglive.ru/p/pulover-s-sherstyu-v-sostave-196554), [202868](https://www.shoppinglive.ru/p/bluzka-iz-100-hlopka-s-vyshivkoy-biserom-202868) |
| Schlankstutz | [204675](https://www.shoppinglive.ru/p/korrektiruyuschee-bodi-iz-bielastichnogo-materiala-s-leopard-204675) |

### Частичные и буквенные таблицы

| Бренд | Примеры карточек Shopping Live |
|---|---|
| Eiszeit | [198639](https://www.shoppinglive.ru/p/bluzka-svobodnogo-kroya-iz-viskozy-198639), [216794](https://www.shoppinglive.ru/p/futbolka-svobodnogo-kroya-s-v-obraznym-vyrezom-i-semnoy-bros-216794), [198636](https://www.shoppinglive.ru/p/bryuki-pryamogo-kroya-iz-100-hlopka-198636) |
| Fabretti | [217823](https://www.shoppinglive.ru/p/tunika-iz-100-hlopka-s-otlozhnym-vorotnikom-i-zastezhkoy-na--217823), [217826](https://www.shoppinglive.ru/p/tunika-iz-100-hlopka-s-yarusnoy-yubkoy-i-yarkim-printom-217826) |
| Maria Bellentani | [177230](https://www.shoppinglive.ru/p/bryuki-177230) |
| Peruzzi | [217169](https://www.shoppinglive.ru/p/plate-midi-s-aktsentnymi-bantami-217169), [217175](https://www.shoppinglive.ru/p/zhaket-iz-fetra-s-asimmetrichnoy-molniey-217175), [217173](https://www.shoppinglive.ru/p/plate-s-zhakkardovoy-vstavkoy-217173) |
| Lia Berti | [180857](https://www.shoppinglive.ru/p/futbolka-iz-elastichnogo-dzhersi-s-aktsentnym-printom-180857) |
| Donna D’Oro | [187520](https://www.shoppinglive.ru/p/uteplennoe-palto-s-shirokoy-gorlovinoy-i-semnym-kapyushonom-187520) |

### Общая таблица магазина, опубликованная для этих брендов

| Бренд | Примеры карточек Shopping Live |
|---|---|
| Helena Vera | [201869](https://www.shoppinglive.ru/p/svobodnyy-longsliv-pryamogo-silueta-201869) |
| Nominee | [207112](https://www.shoppinglive.ru/p/bryuki-pryamogo-kroya-s-elastichnym-poyasom-kuliskoy-i-polos-207112) |
| Calin Doux | [200257](https://www.shoppinglive.ru/p/bluzka-pryamogo-kroya-s-tsvetochnym-kruzhevom-200257) |
| Lilly Bennet | [214141](https://www.shoppinglive.ru/p/ukorochennyy-plasch-dvubortnogo-kroya-iz-ekokozhi-s-golograf-214141) |
| Passegiata | [200661](https://www.shoppinglive.ru/p/longsliv-pryamogo-kroya-s-dekorom-strazami-200661) |
| La Lindeza | [216532](https://www.shoppinglive.ru/p/pulover-relefnoy-vyazki-s-sherstyu-merinosa-v-sostave-216532) |
| A La Tete | [201571](https://www.shoppinglive.ru/p/pryamye-dzhinsy-s-vysokoy-posadkoy-201571) |
| Sei Tu | [217112](https://www.shoppinglive.ru/p/dzhoggery-iz-terri-denima-na-osnove-hlopka-217112) |
| Eva Cambru | [211672](https://www.shoppinglive.ru/p/bridzhi-iz-elastichnogo-trikotazha-s-kontrastnymi-lampasami-211672) |
| Harmonia Sensuum | [191905](https://www.shoppinglive.ru/p/bluzka-s-volanom-i-asimmetrichnoy-liniey-niza-191905) |
| Mitica Luna | [185393](https://www.shoppinglive.ru/p/dzhinsy-zauzhennogo-kroya-iz-elastichnogo-denima-185393) |
| Kioro by Shopping Live | [208483](https://www.shoppinglive.ru/p/plate-rubashka-iz-tensela-i-hlopka-s-tsvetochnoy-vyshivkoy-v-208483) |
| Soufflé | [191505](https://www.shoppinglive.ru/p/myagkiy-hlopkovyy-longsliv-pryamogo-silueta-191505) |
| Villosa | [184943](https://www.shoppinglive.ru/p/dzhinsy-svobodnogo-rasslablennogo-silueta-s-kontrastnymi-vst-184943) |
| Pill | [185058](https://www.shoppinglive.ru/p/top-iz-elastichnogo-trikotazha-s-podkladkoy-na-grudi-185058) |
| PAIS | [181166](https://www.shoppinglive.ru/p/trikotazhnyy-dzhemper-s-dekorativnoy-applikatsiey-strazami-n-181166) |
| Pais Verde | [181285](https://www.shoppinglive.ru/p/asimmetrichnyy-top-iz-elastichnogo-hlopka-181285) |

### Обмеры стельки по артикулам

| Бренд | Примеры карточек Shopping Live |
|---|---|
| Donna D’Oro | [200438](https://www.shoppinglive.ru/p/polubotinki-iz-naturalnoy-kozhi-s-animalisticheskim-printom-200438), [194695](https://www.shoppinglive.ru/p/dutiki-botinki-s-tehnologiey-waterproof-194695), [191214](https://www.shoppinglive.ru/p/legkie-slipony-so-strazami-191214), [200281](https://www.shoppinglive.ru/p/krossovki-iz-setki-naturalnyh-kozhi-i-zamshi-200281) |
| Covani | [217287](https://www.shoppinglive.ru/p/botinki-iz-naturalnoy-kozhi-s-sherstyanoy-podkladkoy-217287), [198069](https://www.shoppinglive.ru/p/dutiki-na-neskolzyaschey-podoshve-198069) |
| Suave | [195704](https://www.shoppinglive.ru/p/botinki-uvelichennoy-polnoty-s-tehnologiey-air-function-195704), [201902](https://www.shoppinglive.ru/p/lofery-iz-naturalnoy-kozhi-201902), [201906](https://www.shoppinglive.ru/p/tufli-s-tehnologiey-air-function-i-dizaynom-pletenie-201906) |
| La Giostra | [212105](https://www.shoppinglive.ru/p/sapogi-iz-naturalnoy-zamshi-i-tekstilya-na-vysokoy-rebristoy-212105), [199606](https://www.shoppinglive.ru/p/kozhanye-lofery-s-tehnologiey-sacchetto-199606) |
| Villosa | [215399](https://www.shoppinglive.ru/p/botilony-iz-naturalnoy-kozhi-na-ustoychivom-kabluke-215399), [215395](https://www.shoppinglive.ru/p/uteplennye-sapogi-iz-kombinatsii-kozhi-i-zamshi-na-neskolzya-215395) |
| Axa | [218013](https://www.shoppinglive.ru/p/tapochki-s-antiskolzyaschey-podoshvoy-antishok-i-tehnologiya-218013), [218019](https://www.shoppinglive.ru/p/tapochki-s-antiskolzyaschey-podoshvoy-antishok-i-tehnologiya-218019), [214128](https://www.shoppinglive.ru/p/tapochki-s-effektom-antishok-i-tehnologiey-deo-fit-214128) |
| DFC Relax | [201273](https://www.shoppinglive.ru/p/tufli-iz-naturalnoy-lakirovannoy-kozhi-201273) |
| Piesanto | [216836](https://www.shoppinglive.ru/p/botinki-iz-naturalnoy-kozhi-raznyh-faktur-s-mehovoy-podkladk-216836) |
| Elena | [215313](https://www.shoppinglive.ru/p/vysokie-kedy-iz-naturalnoy-zamshi-i-kozhi-s-podkladkoy-iz-sh-215313) |
| Парижская коммуна | [198312](https://www.shoppinglive.ru/p/botinki-s-elastichnoy-vstavkoy-na-golenische-uteplennye-natu-198312) |
| Grunberg | [190908](https://www.shoppinglive.ru/p/krossovki-na-gibkoy-legkoy-podoshve-190908) |
| Passegiata | [183890](https://www.shoppinglive.ru/p/kedy-iz-naturalnoy-kozhi-steganoy-faktury-na-utolschennoy-po-183890) |
| Calin Doux | [187801](https://www.shoppinglive.ru/p/botinki-so-steganym-uzorom-i-zaklepkami-na-vysokoy-neskolzya-187801) |
| Mitica Luna | [184390](https://www.shoppinglive.ru/p/lofery-s-dutym-effektom-na-massivnoy-traktornoy-podoshve-184390) |
| Nominee | [187759](https://www.shoppinglive.ru/p/botinki-na-ustoychivom-kabluke-so-shnurovkoy-i-molniey-s-vnu-187759) |
| PAIS | [163653](https://www.shoppinglive.ru/p/sandalii-163653) |
| Vibro Walk | [120655](https://www.shoppinglive.ru/p/krossovki-120655) |
| Peter Kaiser | [204961](https://www.shoppinglive.ru/p/bosonozhki-iz-naturalnoy-zamshi-s-aktsentnym-metallicheskim--204961) |
