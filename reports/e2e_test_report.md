# E2E test report (2026-12-07T00:24:09)

38/38 passed

| Check | Result | Detail |
|---|---|---|
| phone normalised | PASS |  |
| phone pretty | PASS |  |
| links stripped | PASS |  |
| first name skips honorific | PASS |  |
| domain skips directories | PASS |  |
| filter parse | PASS |  |
| filter match | PASS |  |
| dedupe merges same place (<150 m) | PASS |  |
| dedupe keeps other branch + counts it | PASS |  |
| industry by label | PASS |  |
| market resolves to cities | PASS |  |
| channel: mobile -> WhatsApp | PASS |  |
| channel: person email -> Email | PASS |  |
| test mode default (LIVE_SENDING_ENABLED off) | PASS |  |
| --live blocked without LIVE_SENDING_ENABLED | PASS |  |
| TEST_EMAIL set | PASS |  |
| .env git-ignored | PASS |  |
| .env.example has no secrets | PASS |  |
| companies.json exists | PASS | C:\Users\Salim\Downloads\Human_Archive_BD_Agent\data\runs\repair_servicing__delhi-ncr |
| sheet has the exact 15 columns | PASS | ['Rank', 'Company name + website/Maps link', 'Type of business', 'City and number of sites', 'Approx. number of hands-on workers (+ how estimated)', 'Hands-on work we could record (2-3 tasks)', 'Why this company', 'Person to contact (name + title)', 'Backup contact', 'Source', 'First channel (LinkedIn/email/phone/WhatsApp/walk-in/referral)', 'Opening email / DM', 'Priority', 'Checked by you (Yes/No)', 'Edited by hand (Yes/No + what changed)'] |
| ranks are 1..N | PASS |  |
| every row has a source URL | PASS |  |
| every row has a website/Maps link | PASS |  |
| every row has 2-3 tasks | PASS |  |
| worker estimate includes method | PASS |  |
| priority High/Medium/Low | PASS |  |
| all rows verified | PASS |  |
| every named contact has a source URL | PASS | 11 named |
| name 'Abhishek Dhingra' appears on mrpronto.com | PASS |  |
| name 'Shiv Kumar' appears on shivtvrepair.in | PASS |  |
| name 'Gaurav Singh' appears on gs-electronic-service.localo.site | PASS |  |
| name 'Gaurav Singh' appears on g-s-electronic.localo.site | PASS |  |
| every lead has email + DM drafts | PASS |  |
| no links in first emails | PASS |  |
| emails are short (<= 12 lines) | PASS |  |
| verification report has per-check columns | PASS |  |
| verification report lists dropped rows with reasons | PASS |  |
| run log has time + cost | PASS |  |