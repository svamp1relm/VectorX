# VectorX — остаточные задачи после выполнения планов

Этот документ содержит только реально оставшиеся пункты из remediation, project improvement,
GitHub improvement и accessibility документов. Выполненные roadmap и чекбоксы здесь не дублируются.

## P1 — Research export

- [ ] Добавить опциональный raw-trade artifact и параметры analysis в export.
- [ ] Добавить отдельные OOS/robustness reports либо явно ограничить название текущего
  experiment-only report.

**Готово, когда:** экспортируемого набора достаточно для повторения analysis и он остаётся
детерминированным для одного сохранённого результата.

## P1 — PostgreSQL read models и ресурсы

- [ ] Добавить отдельные read-модели для detail metadata, runs и одной equity curve.
- [ ] Устранить оставшиеся N+1 при чтении нескольких runs.
- [ ] Добавить query-count для detail/results/equity и память/время baseline для основных workflows.
- [ ] Добавить независимый верхний лимит `n_trades`, дополняющий лимит runs и произведения.
- [ ] Проверять bounded memory, а не только число insert statements.

**Готово, когда:** каждый endpoint читает только нужные строки и имеет воспроизводимый query/resource budget.

## P2 — Bootstrap и тяжёлый analysis

- [ ] Вычислять moving-block mean через суммы блоков без полного resampled array.
- [ ] Не запускать автоматически тяжёлый UI analysis без подтверждения пользователя; work budget
  остаётся обязательным.

**Готово, когда:** результат seeded bootstrap не меняется, а память ограничена размером блоков и рабочих буферов.

## P2 — TypeScript contracts и legacy UI

- [ ] Строго типизировать `data.source`, historical `runs=1` и API error payloads.
- [ ] Убрать `as never` из API fixtures и добавить typed fixtures для всех strategy variants.
- [ ] Проверить реальный v1 experiment через API/UI и явно показать legacy algorithm version.

**Готово, когда:** нет неполных cast-fixtures, а legacy и v2 experiments различимы в интерфейсе.

## P2 — Accessibility

- [ ] Провести реальную screen-reader проверку loading/error/selected states.

Browser keyboard, contrast и 320/720/1280px EN/RU checks выполняются отдельно и фиксируются в
`../accessibility-checklist.md`.

## P2 — Release operations

- [ ] Документировать порядок minor/patch/hotfix releases, обновления changelog и движения tags.

**Готово, когда:** maintainer может выпустить patch/hotfix только по документированной инструкции.

## Definition of Done

Residual-план можно закрыть после выполнения всех пунктов, зелёных backend/frontend/E2E проверок,
обновления связанных MD и повторного код-ревью без новых high/critical findings.
