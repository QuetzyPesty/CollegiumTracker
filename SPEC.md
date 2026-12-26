# SPEC (approved 2026-12-23)

## Purpose
Estimate each sitting High Court judge's chance of being elevated to the Supreme Court of India, show why,
and keep the underlying data current.

## Users and main flows
- A reader looks up a judge and sees their chance, the factors behind it, and the sources of each fact.
- A reader ranks or filters judges by High Court, gender, chief justice status or years left.
- A reader sees the current collegium, coming Supreme Court vacancies and each High Court's representation.
- A reader explores what could happen next, checks the model against past years and follows chosen judges.
- The maintainer refreshes the data with one command and sees what changed.

## Acceptance criteria
1. Covers every sitting High Court judge in the latest official list, and the count per court matches that list.
2. Each judge has: parent High Court, date of birth or retirement date, appointment dates, bar or service entry,
   chief justice history, gender, and seniority (within the parent court and all-India).
3. Shows each High Court's sanctioned and working strength, and its Supreme Court judges against its share.
4. Shows the current collegium, and for each vacancy date which members will be sitting then.
5. Probabilities come from a model fitted to past elevations, not hand-set weights.
6. The model is tested on years it was not trained on, and the results are shown next to a
   "seniority only" baseline.
7. Each prediction lists the factors that raised and lowered it.
8. A missing value is shown as unknown, never filled with a guess.
9. (Removed 2026-12-23) Caste or community field.
10. Output per judge appears only if the measure can be computed for most courts; its limits are stated.
11. The refresh command reports added, removed and changed judges, and fails loudly if a source changes shape.
12. Runs on Streamlit hosting from a fresh copy: builds its own data, and keeps older data if a source fails.
13. Usable on a phone screen; each judge's profile has its own link.
14. Explains in plain language: a line-by-line breakdown under each judge's graph, past judges in the same
    position, and what would change the estimate.
15. A career paths page reports what happened to past judges (Chief Justice, transfers, age, entry route).
16. The overview disclaimer reads: "This is a simple hypothetical math and stat exercise that deals in
    hypotheticals completely divorced from the real world."
17. Reports whether the High Court a judge moves to is associated with elevation, with uncertainty,
    multiple-testing correction and robustness checks. The draft paper is not published.
18. (Added 2026-12-26) For each Supreme Court seat open or due within three years, shows who the model rates
    highest on that date, and says this use is untested.
19. (Added 2026-12-26) A reader can change one judge's circumstances (Chief Justice and when, posting, parent
    court seats, collegium colleague) and see the chance, now and over the coming years.
20. (Added 2026-12-26) A reader can pick a past year and see the model's top 20 beside what happened,
    including the elevations it missed.
21. (Added 2026-12-26) A reader can follow judges; the list is kept in the page address, with no accounts.
22. (Added 2026-12-26) Five top-level pages; a judge's profile has Summary, Why, What if and Record sections
    and downloads as a one-page document.

## Out of scope
- Direct elevation from the Bar to the Supreme Court.
- Predicting High Court appointments, or additional-to-permanent confirmation.
- Any claim about a judge's integrity or unreported "adverse remarks".

## Decisions
- Personal, non-commercial use (required by the historical dataset).
- Chances are given within 1 year, within 2 years and before retirement.
- Default model is statistical (confirmed 2026-12-23); decision trees stay selectable.

## Open questions
- Will it be published? That affects how rankings of named judges should be shown.
