# cambridge-land-ownership-history: project rules

What is particular to this project. The team's general rules (infinite-source/TEAM.md and the files it points to) are installed by the setup; this file is yours and the setup never overwrites it. Settings the tools read are in infinite-source/project.json.

## About
Curious people who want to know who owned the land in Cambridge, MA, and how it was carved up from about 1850 to today. It is an explorable, searchable map in the style of a 4X strategy game, built only from real public land-ownership records, with an animated history of how the land was divided over time.

## Checks every feature passes
1. **Nothing about one particular case in the code.** Code names no particular customer, record or example it was built on; what is particular lives in data.
2. **It works on a case it was not built on.** A feature that changes what the user sees is shown working on a case nobody looked at while building it, before its epic closes.
3. **No worse than today** (only for parts that make a judgment). Today's version and the new one run on the same stored cases; an agent that did none of the work reads the differences, blind to which side is which.
4. **Every owner has a source.** Every owner name the map shows opens the saved record it came from (atlas sheet and plate, deed book and page, or city dataset and date). A test fails the build if any owner shown has no source.
5. **Fog is explained.** Every lot left under fog in an era has a note listing which sources were searched for it.
6. **It still plays.** Search, clicking a lot, stepping through eras and "Animated history" all work from 1850 to today, at full-city zoom and at lot zoom, in a desktop browser.

## Never
- Show a guessed, inferred or AI-read owner as fact. An owner name read off a scan by a model is checked against the image before it is shown, and keeps its link to that image.
- Fill in a missing owner, date or lot line to make the map look complete.
- Use Civilization's name, art, icons, music, fonts or screen layouts, or anything traced from them.
- Hit a site faster than one request every few seconds, or fetch the same page twice when a saved copy exists. Where curl is refused, the one-time harvest runs through the Claude in Chrome extension, at a person's pace.
- Show more about today's living owners than the City of Cambridge already publishes.
- Spend money (paid APIs, paid record services, cloud bills) without John's yes.

## Spend
No pay-per-use spend (paid APIs, cloud bills, paid record services) without John's yes; the cap is $0, except the S3 source store in John's AWS sandbox (profile sandbox): up to $10 a month, each cost logged on its bead (John, 2026-12-07)

## Reports
- **Updates** (an agent landed, a test broke, a check-in found nothing to do): a Slack DM to @john (Slack user U095K63Q1PW). A few lines each, leading with what changed.
- **Questions and tasks only John can do** (rows 2 to 7 of "Who decides" in infinite-source/TEAM.md, a key to add, an account to open): the Notion database 'Human Task Board — cambridge-land-ownership-history' at https://app.notion.com/p/42fc341c8476817b8f2bd6d60939541c (data source collection://42fc341c-8476-81d0-88f9-000beb079936; properties Task, Status To do/Done, Link to the bead or issue, Details). One item per question or task, with the recommendation and the safe default. The lead reads the answers there at each check-in.
