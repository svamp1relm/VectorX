# VectorX — accessibility checklist

Component и Playwright тесты покрывают базовые механизмы. Этот список предназначен для ручной проверки
перед релизом; его нельзя считать выполненным только по успешной production-сборке.

## Keyboard

- [x] Открытие experiment использует native button и активируется Enter (component + Playwright).
- [x] Главная навигация и справочник активируются клавиатурой (Playwright).
- [x] Batch rows имеют focus/Enter/Space handlers.
- [x] OOS/Robustness открываются из контекста выбранного experiment без повторного ввода ID (Playwright).
- [x] Полный пользовательский workflow пройден только клавиатурой в браузере: Research, Compare variants,
  Guide, experiment detail, Robustness, OOS и возврат к результату (Chromium, 2026-11-22).
- [x] Savings pilot: клавиатурный переход в поле даты открытия и видимый focus outline
  проверены в закрытом E2E (2026-12-18); поля и действия остаются native controls.

## Names и announcements

- [x] Основные view buttons имеют `aria-pressed`.
- [x] Loading/error состояния используют `role=status`/`role=alert` в основных workflows.
- [x] Canvas имеет accessible name.
- [ ] Проведена проверка реальным screen reader.

## Charts и данные

- [x] Equity/histogram имеют раскрываемую табличную альтернативу.
- [x] Chart.js ticks/legend используют theme-aware text color.
- [x] Контраст проверен инструментом в light/dark темах на реальном рендере: computed colors основных
  текстовых элементов и chart text variables, нарушений порога 4.5:1 не найдено (2026-11-22).

## Responsive

- [x] Навигация переносится, таблицы имеют section overflow, definition lists становятся одноколоночными.
- [x] Проверены 320px, 720px и 1280px в EN и RU на длинных названиях, формах и result tables; screenshots
  визуально просмотрены (2026-11-22).
- [x] Нет page-level horizontal overflow; переполненные sections имеют `overflow-x: auto/scroll`.
- [x] Savings pilot: основной сценарий на 320px не создаёт page-level horizontal overflow,
  таблица сравнения скроллится внутри своего контейнера (2026-12-18).
- [x] Savings pilot: на ширине до 640px таблица сравнения заменяется карточками
  «пункт: значение»; заголовок таблицы скрыт, но каждая ячейка получает явную
  метку через `data-label` (2026-12-18).

## Async correctness

- [x] Required request failures видимы и не заменяются нулевыми метриками (component + Playwright).
- [x] Comparison/OOS/Robustness защищены от stale/repeated запусков.
- [x] Null/empty значения отображаются как `—` или явное empty state.
- [x] Savings pilot: loading, пустая выдача, API error, unavailable/stale и неизвестные расчётные
  значения покрыты component/E2E проверками и не маскируются под нулевой результат.

## Как выполнять ручную проверку

1. `./scripts/demo-up.sh && ./scripts/seed_demo.sh`.
2. Открыть `http://127.0.0.1:5173`.
3. Пройти «Исследования», «Сравнение вариантов» и «Справочник» клавиатурой.
4. Открыть historical experiment и перейти к OOS/Robustness из его контекста; проверить возврат к результату.
5. Раскрыть подробную сводку, статистический анализ и параметры; проверить фокус на controls.
6. Переключить EN/RU и Light/Dark.
7. Повторить основные views на ширинах 320/720/1280px, включая длинные названия и таблицы.
8. Заполнить чек-лист результатами и связать его с релизом.
