import * as echarts from "https://cdn.jsdelivr.net/npm/echarts@5.6.0/dist/echarts.esm.min.js"

const state = {
  data: null,
  layoutKey: null,
  timelineMonths: null,
  timelineMonthRange: null,
  isSynchronizingTimeline: false,
  localTimelineRanges: new Map(),
}
const charts = new Map()
const chartBuilders = new Map()
const chartTransitionBuilders = new Map()
const transitionUpdaters = new Map()
const activeTimelineDrag = {
  chartId: null,
  pointerId: null,
  pointerX: 0,
  pointerY: 0,
  previousStartPercent: null,
  previousEndPercent: null,
  activeHandle: null,
}
let timelineTooltipElement = null
let timelineUrlUpdateTimer = 0
const GROUP_SEPARATOR = "\u00a0"
const LOCAL_TIMELINE_CHARTS = new Set(["chart-funding-history"])
const HTML_ESCAPES = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
}
const TIMELINE_START_PARAM = "start"
const TIMELINE_END_PARAM = "end"
const TRAC_CLOSURE_NOTE =
  "Trac tickets come from the public Django Trac CSV query. The export has no exact closure event. Closure dates use the last modification timestamp."
const MONTHLY_TIMELINE_NOTES = [
  "Feature release markers come from version tags on django/django.",
  "Counts and sums are partial for the current month. The chart marks the current month in progress.",
]
const DATA_NOTES = {
  "chart-calendar": [
    "Counts GitHub issues and pull requests opened or closed each day. Also counts Trac tickets opened or closed each day. Covers the last 365 days.",
    TRAC_CLOSURE_NOTE,
  ],
  "chart-contributors": [
    "Counts unique people who opened or closed an item each month.",
    "The chart excludes bots.",
    TRAC_CLOSURE_NOTE,
    ...MONTHLY_TIMELINE_NOTES,
  ],
  "chart-ai": [
    "Uses the self-reported AI Assistance Disclosure checkbox in django/django pull request descriptions.",
    "The page does not audit the checkbox.",
    "Data starts in January 2026.",
    ...MONTHLY_TIMELINE_NOTES,
  ],
  "chart-reviewers-submitters": [
    "Counts unique people who reviewed or opened django/django pull requests each month.",
    "Reviewer history covers the last 5 years.",
    "The chart excludes bots and self-reviews.",
    ...MONTHLY_TIMELINE_NOTES,
  ],
  "chart-reviews": [
    "Counts submitted reviews on django/django pull requests each month.",
    "The chart covers the last 5 years.",
    "The chart excludes bot reviews and reviews by the pull request author.",
    "When a review date is during a fixed fellowship term, the chart counts the review as a Django Fellow review.",
    "The chart uses fixed fellowship terms for current and former Django Fellows.",
    "For other reviewers, the chart uses public membership in the Django organization.",
    ...MONTHLY_TIMELINE_NOTES,
  ],
  "chart-fellowship-workload": [
    "The bars show distinct django/django pull requests reviewed by Django Fellows, Trac tickets triaged, and security work each month for the last 5 years.",
    "When the review date is in a fixed fellowship term, the chart counts the review as Django Fellow work.",
    "Every merge requires a Django Fellow review. The chart does not count merges separately.",
    "The chart excludes bot reviews and reviews by the pull request author.",
    "If a Trac ticket is closed or past Unreviewed, the chart counts it in its creation month. The CSV export has no history of changes. The chart uses the creation month to estimate the triage date.",
    "Security work includes Django CVE advisories from OSV.dev and Trac tickets tagged not-security. The chart uses the publication date of each advisory and the creation date of each ticket.",
    "The Trac export has no keyword history. The chart uses the current keyword for all months.",
    "If a security report does not qualify as a security issue, Django Fellows create a not-security ticket.",
    "The chart shows workload only. It does not measure effort or value.",
    ...MONTHLY_TIMELINE_NOTES,
  ],
  "chart-trac-flow": [
    "Counts opened and closed Trac tickets each month. The line shows the open backlog.",
    TRAC_CLOSURE_NOTE,
    ...MONTHLY_TIMELINE_NOTES,
  ],
  "chart-django-flow": [
    "Counts opened and closed django/django pull requests each month. The line shows the open backlog.",
    ...MONTHLY_TIMELINE_NOTES,
  ],
  "chart-org-flow": [
    "Combines issues and pull requests across all public django organization repositories.",
    "It counts activity, not code quality.",
    ...MONTHLY_TIMELINE_NOTES,
  ],
  "chart-pr-outcomes": [
    "Splits django/django pull requests into merged and closed without merge each month.",
    "Issues closed as completed count as resolved. Other closure reasons form the closed other group.",
    ...MONTHLY_TIMELINE_NOTES,
  ],
  "chart-security-work": [
    "The chart counts Django CVE advisories from OSV.dev by publication date.",
    "The chart counts Trac tickets tagged not-security by creation date.",
    "The Trac export has no keyword history. The chart uses the current keyword for all months.",
    "If a security report does not qualify as a security issue, Django Fellows create a not-security ticket.",
    "The chart combines both sources to show the volume of security work. The sources are incomplete. The chart does not add these counts to public totals.",
    ...MONTHLY_TIMELINE_NOTES,
  ],
  "chart-cves": [
    "The chart uses the OSV.dev vulnerability database for the PyPI django package.",
    "The chart counts each unique CVE identifier by its publication date. If OSV has multiple records for a CVE, the chart counts that CVE once.",
    "If NVD has a publication date, the chart uses that date. If NVD has no date, the chart uses the PyPI advisory database date.",
    "OSV lists an advisory after a fixed version is available. As a result, the chart shows confirmed and patched issues together.",
    "CVE publication dates can come after disclosure. The chart does not include private or embargoed security work.",
    ...MONTHLY_TIMELINE_NOTES,
  ],
  "chart-not-security": [
    "The chart counts Trac tickets with the not-security keyword in the current Trac export.",
    "Each bar shows the net change in open tickets for one month. The chart adds opened tickets and subtracts fixed and other closures.",
    "The last bar shows the current open backlog.",
    "The tooltip shows opened tickets, fixed closures, other closures, the net change, and the open backlog.",
    "The export has no keyword history. The chart uses the current keyword for all months.",
    "Trac not-security tags are incomplete. The chart does not show all security hardening work.",
    TRAC_CLOSURE_NOTE,
    ...MONTHLY_TIMELINE_NOTES,
  ],
  "chart-triage-queues": [
    "Shows a current snapshot of open Trac tickets grouped by queue.",
    "Queues follow the documented Django triage workflow.",
    "Accepted tickets with a patch and no flags are in the pull request review queue.",
    "Accepted tickets with patch flags wait on the author.",
  ],
  "chart-patch": [
    "Splits all closed Trac tickets by the Has patch flag.",
    "It includes invalid, duplicate, and wontfix closures.",
    TRAC_CLOSURE_NOTE,
    ...MONTHLY_TIMELINE_NOTES,
  ],
  "chart-resolution": [
    "Stacks monthly Trac closures by resolution.",
    "Counts fixed tickets and other closures separately. It also counts tickets closed without a resolution separately.",
    TRAC_CLOSURE_NOTE,
    ...MONTHLY_TIMELINE_NOTES,
  ],
  "chart-open-type": ["Shows a current snapshot of open Trac tickets by type."],
  "chart-open-flags": [
    "Shows a current snapshot of open Trac tickets by patch and review state.",
    "Accepted tickets with a patch and no flags count as ready for review.",
    "Accepted tickets with patch flags wait on the author.",
  ],
  "chart-components": ["Shows a current snapshot of open Trac tickets by component."],
  "chart-code-half-life": [
    "The chart uses django/django git history. It tracks Python files under django/ by final feature release tag and main.",
    "Feature release tags such as 5.2, 6.0, and 6.1 define release snapshots. The chart skips patch tags such as 5.2.1 and prerelease tags.",
    "Each release snapshot uses the final release tag tree. Release rows count lines added since the previous feature release that remain in that release. The chart excludes patch release backports after the feature release.",
    "The main row counts lines added on main after the latest final feature release that remain on main. The main column counts release lines that remain on main.",
    "Cells show the count of lines that remain in each later release or main. Colors show the share that remains.",
    "The 1.0 row includes all Python lines at the 1.0 release.",
    "The chart excludes formatting-only revisions in .git-blame-ignore-revs.",
  ],
  "chart-contributor-tenure": [
    "The chart uses django/django git history. It tracks commit authors for all files by final feature release tag and main.",
    "Feature release tags such as 5.2, 6.0, and 6.1 define release labels. The chart skips patch tags such as 5.2.1 and prerelease tags.",
    "Each release row counts unique commit authors with new commits since the previous feature release. The main row counts contributors with commits on main after the latest final feature release. Both rows include authors of merge commits and side-branch commits.",
    "The 1.0 row includes all contributors at the 1.0 release. The chart counts commits from a merged pull request in the feature release that merged it.",
    "Mean tenure counts feature releases from the first release to the last release of a contributor. The count includes the first release and the last release. Mean tenure includes only contributors with commits in at least one feature release. It excludes main-only contributors from the denominator.",
    "Cells show the count of contributors from that row who also contributed in each later release or main. Colors show the share that also contributed.",
    "The chart excludes bots by commit author name and email. It identifies contributors by commit author email.",
  ],
  "chart-ticket-age-scatter": [
    "Matches fixed Trac tickets to merged django/django pull requests. The match uses an explicit Fixed #N or Fixes #N reference in the pull request title.",
    "Each ticket appears once. When multiple main-branch pull requests reference the same ticket, the chart uses the latest merged pull request.",
    "The chart uses the merge date for the 2-year window. It excludes backports, reverts, refs, and follow-up pull requests. It excludes bots.",
    "Ticket age is the time from Trac creation to last modification. The CSV export has no exact closure event. As a result, edits after closure make ticket age longer than the time to closure. Ticket #36052 and ticket #35444 are examples.",
    "The chart uses a minimum ticket age of 1 hour. The log scale cannot show a ticket age of zero.",
    "Lines of code count additions and deletions in the pull request. The chart excludes pull requests with zero line changes. Both axes use a log scale.",
  ],
  "chart-funding-history": [
    "Uses annual Form 990 filings from ProPublica Nonprofit Explorer for the Django Software Foundation, EIN 26-2708549.",
    "Covers 2016 through 2024. The 2018 filing is Form 990-EZ.",
    "Bars show total revenue and total functional expenses for each year side by side.",
    "The line shows reported year-end total assets.",
  ],
  "chart-funding-breakdown": [
    "Uses figures from the DSF 2024 Annual Impact Report.",
    "Donations and revenue add up to the reported 2024 budget. The inner ring splits donations from revenue. The outer ring splits corporate and individual donations.",
    "Form 990 investment income splits revenue. The chart shows the remaining amount as other income.",
    "The chart splits spending into wages, grants, fees and hosting, and the reported surplus.",
    "Totals can differ slightly from Form 990 filings because of reporting and rounding.",
  ],
  "chart-funding-balance": [
    "Uses treasurer-reported USD balances in DSF board meeting minutes from django/dsf-minutes.",
    "Each meeting reports the balance at the end of the previous month. Points use that month-end date, not the meeting date.",
    "The chart has no data for some months. Values are unaudited.",
    "The minutes round balances to whole dollars in some months.",
  ],
  "critical-project-funding": [
    "Projects are Django-classified PyPI packages with more than 2.5 million monthly downloads.",
    "The chart excludes the django package, markdownify, and repositories under the django GitHub organization.",
    "Package classifiers come from the public PyPI BigQuery distribution metadata table. Download counts are the latest 30-day totals from top-pypi-packages.",
    "The x axis shows monthly PyPI downloads.",
    "The chart counts current public GitHub sponsors for sponsor accounts. It finds accounts in package metadata, repository .github/FUNDING.yml files, and account .github repository defaults. Only GitHub Sponsors URLs count. The chart excludes other funding platforms, such as OpenCollective. The chart shows a sponsor count, not a dollar amount.",
    "The chart aggregates sponsor accounts for each project. Some accounts cover several projects, such as TypedDjango, Encode, and adamchainz.",
    "Bubble size shows the count of unique commit authors on the default branch in the last 90 days. The chart excludes bots.",
    "Bubble color goes from coral for individual sponsors to green for organization sponsors. The chart does not classify private sponsors.",
    "Projects with no funding config or sponsor account count as zero. A project without public sponsors can still have funding.",
    "Both axes use a non-linear scale. The download axis starts at 2.5 million. Sponsor counts use a log scale with an offset of one. This keeps zero sponsors visible.",
  ],
  "chart-pipeline-waterfall": [
    "The chart combines New Features board stages and DEP stages from django/deps into a current snapshot.",
    "The chart aligns DEP draft with refinement, DEP accepted with in progress, and DEP final with done.",
    "The chart shows Needs maintainer separately.",
    "Board counts come from the public Django New Features project board.",
    "DEP stage counts come from directories in django/deps.",
  ],
  "chart-feature-labels": [
    "Counts open issues in django/new-features by top label each month.",
    "Data starts in April 2025.",
    "One issue can have more than one label.",
    ...MONTHLY_TIMELINE_NOTES,
  ],
  "chart-nf-open": [
    "Counts opened and closed Trac new feature tickets each month. The line shows the open backlog.",
    "Accepted new feature tickets must first pass the New Features board or a DEP.",
    TRAC_CLOSURE_NOTE,
    ...MONTHLY_TIMELINE_NOTES,
  ],
  "deps-card": [
    "Shows current DEP stage counts from directories in django/deps.",
    "Open items come from open issues and pull requests in django/deps.",
    "Stage counts are a current snapshot.",
  ],
  "new-features-card": [
    "Shows current stages from the public Django New Features project board.",
    "The open issues list comes from django/new-features.",
    "The new feature backlog counts open board items. Its 90-day change compares issues opened and closed in django/new-features.",
    "Raw issue and pull request totals do not measure feature health.",
  ],
}
const GITHUB_ORGANIZATION_URL = "https://github.com/orgs/django/repositories"
const GITHUB_DJANGO_URL = "https://github.com/django/django"
const GITHUB_DJANGO_PULLS_URL = "https://github.com/django/django/pulls"
const GITHUB_DEPS_URL = "https://github.com/django/deps"
const GITHUB_NEW_FEATURES_URL = "https://github.com/django/new-features/issues"
const NEW_FEATURES_BOARD_URL = "https://github.com/orgs/django/projects/24/views/1"
const TRAC_QUERY_URL = "https://code.djangoproject.com/query"
const TRAC_OPEN_QUERY_URL = `${TRAC_QUERY_URL}?status=!closed`
const TRAC_CLOSED_QUERY_URL = `${TRAC_QUERY_URL}?status=closed`
const DSF_2024_REPORT_URL = "https://www.djangoproject.com/foundation/reports/2024/"
const DSF_FELLOWS_URL = "https://www.djangoproject.com/fundraising/#who-are-the-django-fellows"
const PROPUBLICA_DSF_URL = "https://projects.propublica.org/nonprofits/organizations/262708549"
const DSF_MINUTES_URL = "https://github.com/django/dsf-minutes"
const PYPI_BIGQUERY_URL = "https://docs.pypi.org/api/bigquery/"
const TOP_PYPI_PACKAGES_URL = "https://hugovk.github.io/top-pypi-packages/"
const GITHUB_SPONSORS_URL = "https://github.com/sponsors"
const OSV_URL = "https://osv.dev/"
const DATA_SOURCES = {
  "chart-calendar": [
    { label: "GitHub", url: GITHUB_ORGANIZATION_URL },
    { label: "Trac", url: TRAC_QUERY_URL },
  ],
  "chart-contributors": [
    { label: "GitHub", url: GITHUB_ORGANIZATION_URL },
    { label: "Trac", url: TRAC_QUERY_URL },
  ],
  "chart-ai": [{ label: "GitHub", url: GITHUB_DJANGO_PULLS_URL }],
  "chart-reviewers-submitters": [{ label: "GitHub", url: GITHUB_DJANGO_PULLS_URL }],
  "chart-reviews": [
    { label: "GitHub", url: GITHUB_DJANGO_PULLS_URL },
    { label: "Django Fellows", url: DSF_FELLOWS_URL },
  ],
  "chart-fellowship-workload": [
    { label: "GitHub", url: GITHUB_DJANGO_PULLS_URL },
    { label: "Trac", url: TRAC_QUERY_URL },
    { label: "OSV.dev", url: OSV_URL },
    { label: "Django Fellows", url: DSF_FELLOWS_URL },
  ],
  "chart-trac-flow": [{ label: "Trac", url: TRAC_QUERY_URL }],
  "chart-django-flow": [{ label: "GitHub", url: GITHUB_DJANGO_PULLS_URL }],
  "chart-org-flow": [{ label: "GitHub", url: GITHUB_ORGANIZATION_URL }],
  "chart-pr-outcomes": [{ label: "GitHub", url: GITHUB_DJANGO_PULLS_URL }],
  "chart-security-work": [
    { label: "OSV.dev", url: OSV_URL },
    { label: "Trac", url: TRAC_QUERY_URL },
  ],
  "chart-cves": [{ label: "OSV.dev", url: OSV_URL }],
  "chart-not-security": [{ label: "Trac", url: TRAC_QUERY_URL }],
  "chart-triage-queues": [{ label: "Trac", url: TRAC_OPEN_QUERY_URL }],
  "chart-patch": [{ label: "Trac", url: TRAC_CLOSED_QUERY_URL }],
  "chart-resolution": [{ label: "Trac", url: TRAC_CLOSED_QUERY_URL }],
  "chart-open-type": [{ label: "Trac", url: TRAC_OPEN_QUERY_URL }],
  "chart-open-flags": [{ label: "Trac", url: TRAC_OPEN_QUERY_URL }],
  "chart-components": [{ label: "Trac", url: TRAC_OPEN_QUERY_URL }],
  "chart-code-half-life": [{ label: "Git history", url: GITHUB_DJANGO_URL }],
  "chart-contributor-tenure": [{ label: "Git history", url: GITHUB_DJANGO_URL }],
  "chart-ticket-age-scatter": [
    { label: "Trac", url: TRAC_CLOSED_QUERY_URL },
    { label: "GitHub", url: GITHUB_DJANGO_PULLS_URL },
  ],
  "chart-pipeline-waterfall": [
    { label: "New Features board", url: NEW_FEATURES_BOARD_URL },
    { label: "django/deps", url: GITHUB_DEPS_URL },
  ],
  "chart-feature-labels": [{ label: "GitHub", url: GITHUB_NEW_FEATURES_URL }],
  "chart-nf-open": [{ label: "Trac", url: TRAC_QUERY_URL }],
  "deps-card": [{ label: "GitHub", url: GITHUB_DEPS_URL }],
  "new-features-card": [
    { label: "GitHub", url: GITHUB_NEW_FEATURES_URL },
    { label: "New Features board", url: NEW_FEATURES_BOARD_URL },
  ],
  "chart-funding-history": [{ label: "ProPublica Nonprofit Explorer", url: PROPUBLICA_DSF_URL }],
  "chart-funding-breakdown": [
    { label: "DSF 2024 report", url: DSF_2024_REPORT_URL },
    { label: "ProPublica Nonprofit Explorer", url: PROPUBLICA_DSF_URL },
  ],
  "chart-funding-balance": [{ label: "DSF board minutes", url: DSF_MINUTES_URL }],
  "critical-project-funding": [
    { label: "PyPI BigQuery", url: PYPI_BIGQUERY_URL },
    { label: "Top PyPI packages", url: TOP_PYPI_PACKAGES_URL },
    { label: "GitHub Sponsors", url: GITHUB_SPONSORS_URL },
  ],
}

function escapeHtml(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, (char) => HTML_ESCAPES[char])
}

function createDataSourceTag(color, source, notesKey, title) {
  return `<button type="button" class="tag tag-button ${escapeHtml(color)}" data-notes="${escapeHtml(notesKey)}" aria-label="Data notes for ${escapeHtml(title)}"><span>${escapeHtml(source)}</span><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="2"/><path d="M12 11v5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><circle cx="12" cy="8" r="1" fill="currentColor"/></svg></button>`
}

function openDataNotesDialog(notesKey, sourceButton) {
  const dialog = document.getElementById("data-notes-dialog")
  const notes = DATA_NOTES[notesKey]
  if (!dialog || !notes) return
  const card = sourceButton.closest(".card")
  const title = card?.querySelector("h3")?.textContent?.trim() || "Data notes"
  const source =
    sourceButton.querySelector("span")?.textContent?.trim() || sourceButton.textContent.trim()
  const sources = DATA_SOURCES[notesKey] || [{ label: source }]
  const sourceContent = document.createDocumentFragment()
  sourceContent.append("Data source: ")
  sources.forEach((sourceItem, index) => {
    if (index > 0) sourceContent.append(" + ")
    if (sourceItem.url) {
      const sourceLink = document.createElement("a")
      sourceLink.className = "inline-link"
      sourceLink.href = sourceItem.url
      sourceLink.target = "_blank"
      sourceLink.rel = "noopener"
      sourceLink.textContent = sourceItem.label
      sourceContent.append(sourceLink)
    } else {
      sourceContent.append(sourceItem.label)
    }
  })
  document.getElementById("data-notes-dialog-title").textContent = title
  document.getElementById("data-notes-dialog-sources").replaceChildren(sourceContent)
  document.getElementById("data-notes-dialog-notes").replaceChildren(
    ...notes.map((note) => {
      const noteItem = document.createElement("li")
      noteItem.textContent = note
      return noteItem
    }),
  )
  const generatedAt = state.data?.meta?.generated_at
  document.getElementById("data-notes-dialog-updated").textContent = generatedAt
    ? `Updated hourly at minute 0 UTC from public Django sources. Last update: ${formatUtcDateTime(generatedAt)}.`
    : "Updated hourly at minute 0 UTC from public Django sources."
  dialog.showModal()
}

function bindDataNotesDialog() {
  document.addEventListener("click", (event) => {
    const sourceButton = event.target.closest("[data-notes]")
    if (!sourceButton) return
    openDataNotesDialog(sourceButton.dataset.notes, sourceButton)
  })
  const dialog = document.getElementById("data-notes-dialog")
  if (!dialog) return
  dialog.querySelector("[data-notes-dialog-close]")?.addEventListener("click", () => dialog.close())
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close()
  })
}

function formatLocalizedValue(value, options) {
  return Number(value).toLocaleString("en-US", options).replaceAll(",", GROUP_SEPARATOR)
}

function formatCount(value) {
  return formatLocalizedValue(value == null ? 0 : value)
}

function formatCompactCount(value) {
  return formatLocalizedValue(value == null ? 0 : value, {
    notation: "compact",
    maximumFractionDigits: 1,
  })
}

function formatSiCount(value, options) {
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return "n/a"
  const maximumFractionDigits = options?.maximumFractionDigits ?? 1
  const absolute = Math.abs(numeric)
  const units = [
    ["T", 1e12],
    ["G", 1e9],
    ["M", 1e6],
    ["k", 1e3],
  ]
  for (let index = 0; index < units.length; index += 1) {
    const [suffix, factor] = units[index]
    if (absolute < factor) continue
    const scaled = numeric / factor
    const rounded = Number(scaled.toFixed(maximumFractionDigits))
    if (Math.abs(rounded) >= 1000 && index > 0) {
      const [nextSuffix, nextFactor] = units[index - 1]
      return `${formatLocalizedValue(numeric / nextFactor, { maximumFractionDigits })}${nextSuffix}`
    }
    return `${formatLocalizedValue(scaled, { maximumFractionDigits })}${suffix}`
  }
  return formatLocalizedValue(numeric, { maximumFractionDigits: 0 })
}

function formatPercent(value) {
  if (value == null || Number.isNaN(value)) return "n/a"
  return `${formatLocalizedValue(value * 100, { maximumFractionDigits: 1 })}%`
}

function formatRatio(value) {
  if (value == null || !Number.isFinite(value)) return "n/a"
  return formatLocalizedValue(value, { maximumFractionDigits: 1 })
}

function formatCurrency(value, options = {}) {
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return "n/a"
  const digits = options.digits ?? 0
  return formatLocalizedValue(numeric, {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
}

function formatCompactCurrency(value) {
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return "n/a"
  return `$${formatSiCount(numeric, { maximumFractionDigits: 1 })}`
}

function formatIsoDate(value) {
  let parsed
  if (typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value)) {
    parsed = new Date(`${value}T00:00:00Z`)
  } else {
    parsed = new Date(value)
  }
  if (Number.isNaN(parsed.getTime())) return String(value ?? "")
  return parsed.toLocaleDateString("en-GB", { dateStyle: "medium", timeZone: "UTC" })
}

function formatUtcDateTime(value) {
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return value || "n/a"
  return `${parsed.toLocaleString("en-GB", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "UTC",
  })} UTC`
}

function rgba(color, alpha) {
  const value = String(color || "").trim()
  if (!value) return `rgba(128, 128, 128, ${alpha})`
  if (value.startsWith("#")) {
    let hex = value.slice(1)
    if (hex.length === 3) {
      hex = hex
        .split("")
        .map((char) => char + char)
        .join("")
    }
    const parsed = Number.parseInt(hex, 16)
    if (Number.isNaN(parsed)) return `rgba(128, 128, 128, ${alpha})`
    return `rgba(${(parsed >> 16) & 255}, ${(parsed >> 8) & 255}, ${parsed & 255}, ${alpha})`
  }
  const match = value.match(/^rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)/i)
  if (match) return `rgba(${match[1]}, ${match[2]}, ${match[3]}, ${alpha})`
  return value
}

function getChartColors() {
  const probe = document.createElement("span")
  probe.hidden = true
  document.body.append(probe)

  function read(name) {
    probe.style.color = `var(${name})`
    return getComputedStyle(probe).color
  }

  const colors = {
    text: read("--text"),
    muted: read("--muted"),
    border: read("--border"),
    grid: read("--grid"),
    surface: read("--surface-solid"),
    tooltipBg: read("--tooltip-bg"),
    green: read("--green"),
    greenBright: read("--green-bright"),
    blue: read("--blue"),
    amber: read("--amber"),
    coral: read("--coral"),
    purple: read("--purple"),
    cyan: read("--cyan"),
    slate: read("--slate"),
    indigo: read("--indigo"),
    cal0: read("--cal-0"),
    cal1: read("--cal-1"),
    cal2: read("--cal-2"),
    cal3: read("--cal-3"),
    cal4: read("--cal-4"),
  }

  probe.remove()
  return colors
}

async function fetchDashboardData() {
  const names = [
    "meta",
    "github",
    "trac",
    "events",
    "proposals",
    "scatter",
    "code_half_life",
    "funding",
    "fellowship",
    "contributor_tenure",
    "security",
  ]
  const optionalNames = new Set(["fellowship"])
  const entries = await Promise.all(
    names.map(async (name) => {
      const response = await fetch(`./data/${name}.json`, { cache: "no-store" })
      if (!response.ok) {
        if (optionalNames.has(name) && response.status === 404) {
          return [name, null]
        }
        throw new Error(`Failed to load ${name}.json (${response.status})`)
      }
      return [name, await response.json()]
    }),
  )
  state.data = Object.fromEntries(entries)
}

function createAxisBase(colors) {
  return {
    axisLine: { lineStyle: { color: colors.border } },
    axisTick: { show: false },
    axisLabel: { color: colors.muted, fontSize: 11 },
    splitLine: { lineStyle: { color: colors.grid } },
    nameTextStyle: { color: colors.muted, fontSize: 11 },
  }
}

function createTooltipBase(colors, trigger) {
  return {
    trigger: trigger || "axis",
    backgroundColor: colors.tooltipBg,
    borderColor: colors.border,
    borderWidth: 1,
    padding: [10, 12],
    textStyle: { color: colors.text, fontSize: 12 },
    extraCssText: "border-radius: 12px; box-shadow: 0 14px 34px rgba(0, 0, 0, 0.22);",
    axisPointer: { type: "line", lineStyle: { color: colors.border } },
  }
}

function createLegendBase(colors) {
  return {
    type: "scroll",
    top: 0,
    left: 0,
    right: 0,
    itemWidth: 10,
    itemHeight: 10,
    itemGap: 14,
    icon: "roundRect",
    textStyle: { color: colors.muted, fontSize: 11 },
    pageIconColor: colors.green,
    pageTextStyle: { color: colors.muted },
  }
}

function showToast(message) {
  const toast = document.getElementById("share-toast")
  if (!toast) return
  toast.textContent = message
  toast.classList.add("visible")
  globalThis.clearTimeout(showToast.timer)
  showToast.timer = globalThis.setTimeout(() => {
    toast.classList.remove("visible")
  }, 1800)
}

async function copyShareUrl(hash, message) {
  const url = createShareUrl(hash)
  let copied = false
  try {
    await navigator.clipboard.writeText(url)
    copied = true
  } catch (error) {
    const field = document.createElement("textarea")
    field.value = url
    field.style.position = "fixed"
    field.style.opacity = "0"
    document.body.append(field)
    field.select()
    copied = document.execCommand("copy")
    field.remove()
  }
  if (!copied) {
    showToast("Link copy failed")
    return
  }
  if (globalThis.location.protocol.startsWith("http")) {
    globalThis.history.replaceState(null, "", url)
  }
  showToast(message)
}

function createHeadingSlug(text) {
  return (
    text
      .toLowerCase()
      .normalize("NFKD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "") || "section"
  )
}

function enhanceHeadings() {
  const used = new Set()
  for (const heading of document.querySelectorAll("main h1, main h2, main h3")) {
    const text = (heading.innerText || heading.textContent).trim().replace(/\s+/g, " ")
    if (!text) continue
    let slug = heading.id || createHeadingSlug(text)
    if (used.has(slug)) {
      let suffix = 2
      const base = slug
      while (used.has(`${base}-${suffix}`)) suffix += 1
      slug = `${base}-${suffix}`
    }
    heading.id = slug
    used.add(slug)
    if (heading.querySelector(".heading-anchor")) continue
    const button = document.createElement("button")
    button.type = "button"
    button.className = "heading-anchor"
    button.setAttribute("aria-label", `Copy link to ${text}`)
    button.title = `Copy link to ${text}`
    button.innerHTML =
      '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M10 13a5 5 0 0 0 7.07 0l2.83-2.83a5 5 0 0 0-7.07-7.07L11 4.93M14 11a5 5 0 0 0-7.07 0L4.1 13.83a5 5 0 0 0 7.07 7.07L13 19.07" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    button.addEventListener("click", () => {
      copyShareUrl(`#${heading.id}`, "Section link copied")
      button.classList.add("copied")
      globalThis.setTimeout(() => button.classList.remove("copied"), 1200)
    })
    heading.append(button)
  }
}

function getChartTitle(element) {
  const card = element.closest(".card")
  const heading = card.querySelector(".card-head h3")
  const subheading = element.closest(".funding-pie")?.querySelector("h4")?.textContent?.trim()
  const cardTitle = heading.textContent.trim()
  if (!cardTitle) {
    throw new Error(`Missing chart title for ${element.id}`)
  }
  return subheading ? `${cardTitle}: ${subheading}` : cardTitle
}

function getChartDescription(element) {
  const card = element.closest(".card")
  const description = card.querySelector(".card-head p").textContent.trim().replace(/\s+/g, " ")
  if (!description) {
    throw new Error(`Missing chart description for ${element.id}`)
  }
  return description
}

class ChartImage {
  // Use 3840 for 4K exports.
  static WIDTH = 1920
  static BASE_WIDTH = 960
  static BASE_HEIGHT = 540
  static HEIGHT = (ChartImage.WIDTH * ChartImage.BASE_HEIGHT) / ChartImage.BASE_WIDTH
  static PIXEL_RATIO = ChartImage.WIDTH / ChartImage.BASE_WIDTH
  static CREDIT_TEXT = globalThis.location.origin
  static CREDIT_ICONS = ["cc", "by"]
  static CREDIT_ICON_SIZE = 12
  static CREDIT_ICON_GAP = 2
  static CREDIT_ICON_TEXT_GAP = 4
  static CREDIT_ICON_PATHS = {
    cc: new Path2D(
      "M37.441-3.5c8.951,0,16.572,3.125,22.857,9.372c3.008,3.009,5.295,6.448,6.857,10.314c1.561,3.867,2.344,7.971,2.344,12.314c0,4.381-0.773,8.486-2.314,12.313c-1.543,3.828-3.82,7.21-6.828,10.143c-3.123,3.085-6.666,5.448-10.629,7.086c-3.961,1.638-8.057,2.457-12.285,2.457s-8.276-0.808-12.143-2.429c-3.866-1.618-7.333-3.961-10.4-7.027c-3.067-3.066-5.4-6.524-7-10.372S5.5,32.767,5.5,28.5c0-4.229,0.809-8.295,2.428-12.2c1.619-3.905,3.972-7.4,7.057-10.486C21.08-0.394,28.565-3.5,37.441-3.5z M37.557,2.272c-7.314,0-13.467,2.553-18.458,7.657c-2.515,2.553-4.448,5.419-5.8,8.6c-1.354,3.181-2.029,6.505-2.029,9.972c0,3.429,0.675,6.734,2.029,9.913c1.353,3.183,3.285,6.021,5.8,8.516c2.514,2.496,5.351,4.399,8.515,5.715c3.161,1.314,6.476,1.971,9.943,1.971c3.428,0,6.75-0.665,9.973-1.999c3.219-1.335,6.121-3.257,8.713-5.771c4.99-4.876,7.484-10.99,7.484-18.344c0-3.543-0.648-6.895-1.943-10.057c-1.293-3.162-3.18-5.98-5.654-8.458C50.984,4.844,44.795,2.272,37.557,2.272z M37.156,23.187l-4.287,2.229c-0.458-0.951-1.019-1.619-1.685-2c-0.667-0.38-1.286-0.571-1.858-0.571c-2.856,0-4.286,1.885-4.286,5.657c0,1.714,0.362,3.084,1.085,4.113c0.724,1.029,1.791,1.544,3.201,1.544c1.867,0,3.181-0.915,3.944-2.743l3.942,2c-0.838,1.563-2,2.791-3.486,3.686c-1.484,0.896-3.123,1.343-4.914,1.343c-2.857,0-5.163-0.875-6.915-2.629c-1.752-1.752-2.628-4.19-2.628-7.313c0-3.048,0.886-5.466,2.657-7.257c1.771-1.79,4.009-2.686,6.715-2.686C32.604,18.558,35.441,20.101,37.156,23.187z M55.613,23.187l-4.229,2.229c-0.457-0.951-1.02-1.619-1.686-2c-0.668-0.38-1.307-0.571-1.914-0.571c-2.857,0-4.287,1.885-4.287,5.657c0,1.714,0.363,3.084,1.086,4.113c0.723,1.029,1.789,1.544,3.201,1.544c1.865,0,3.18-0.915,3.941-2.743l4,2c-0.875,1.563-2.057,2.791-3.541,3.686c-1.486,0.896-3.105,1.343-4.857,1.343c-2.896,0-5.209-0.875-6.941-2.629c-1.736-1.752-2.602-4.19-2.602-7.313c0-3.048,0.885-5.466,2.658-7.257c1.77-1.79,4.008-2.686,6.713-2.686C51.117,18.558,53.938,20.101,55.613,23.187z",
    ),
    by: new Path2D(
      "M37.443-3.5c8.988,0,16.57,3.085,22.742,9.257C66.393,11.967,69.5,19.548,69.5,28.5c0,8.991-3.049,16.476-9.145,22.456C53.879,57.319,46.242,60.5,37.443,60.5c-8.649,0-16.153-3.144-22.514-9.43C8.644,44.784,5.5,37.262,5.5,28.5c0-8.761,3.144-16.342,9.429-22.742C21.101-0.415,28.604-3.5,37.443-3.5z M37.557,2.272c-7.276,0-13.428,2.553-18.457,7.657c-5.22,5.334-7.829,11.525-7.829,18.572c0,7.086,2.59,13.22,7.77,18.398c5.181,5.182,11.352,7.771,18.514,7.771c7.123,0,13.334-2.607,18.629-7.828c5.029-4.838,7.543-10.952,7.543-18.343c0-7.276-2.553-13.465-7.656-18.571C50.967,4.824,44.795,2.272,37.557,2.272z M46.129,20.557v13.085h-3.656v15.542h-9.944V33.643h-3.656V20.557c0-0.572,0.2-1.057,0.599-1.457c0.401-0.399,0.887-0.6,1.457-0.6h13.144c0.533,0,1.01,0.2,1.428,0.6C45.918,19.5,46.129,19.986,46.129,20.557z M33.042,12.329c0-3.008,1.485-4.514,4.458-4.514s4.457,1.504,4.457,4.514c0,2.971-1.486,4.457-4.457,4.457S33.042,15.3,33.042,12.329z",
    ),
  }
  static TITLE_FONT_SIZE = 24
  static DESCRIPTION_FONT_SIZE = 18
  static ATTRIBUTION_FONT_SIZE = 12
  static FOOTER_LINE_HEIGHT_RATIO = 1.2
  static FOOTER_LINE_GAP = 2
  static FOOTER_CELL_GAP = 4
  static FOOTER_COLUMN_GAP = 20
  static FOOTER_PADDING_X = 12
  static FOOTER_PADDING_BOTTOM = 10
  static FOOTER_PADDING_TOP = 4

  constructor(id) {
    this.id = id
    this.element = document.getElementById(id)
    if (!this.element) {
      throw new Error(`Missing chart element for ${id}`)
    }
  }

  getDataSourceLabels() {
    const card = this.element.closest(".card")
    const notesKey = card.querySelector("[data-notes]").dataset.notes
    const sources = DATA_SOURCES[notesKey]
    if (!sources?.length) {
      throw new Error(`Missing data sources for ${this.id}`)
    }
    return sources.map((source) => source.label)
  }

  static wrapText(context, text, maxWidth) {
    const words = text.split(/\s+/).filter(Boolean)
    if (!words.length) {
      throw new Error("Cannot wrap empty text")
    }
    const lines = []
    let line = words[0]
    for (const word of words.slice(1)) {
      const candidate = `${line} ${word}`
      if (context.measureText(candidate).width <= maxWidth) {
        line = candidate
      } else {
        lines.push(line)
        line = word
      }
    }
    lines.push(line)
    return lines
  }

  static getCreditPrefixWidth(icons) {
    if (!icons?.length) return 0
    return (
      icons.length * ChartImage.CREDIT_ICON_SIZE +
      (icons.length - 1) * ChartImage.CREDIT_ICON_GAP +
      ChartImage.CREDIT_ICON_TEXT_GAP
    )
  }

  static drawCreditIcon(context, icon, x, y, color) {
    const path = ChartImage.CREDIT_ICON_PATHS[icon]
    if (!path) {
      throw new Error(`Unknown credit icon: ${icon}`)
    }
    context.save()
    context.fillStyle = color
    context.translate(x, y)
    context.scale(ChartImage.CREDIT_ICON_SIZE / 64, ChartImage.CREDIT_ICON_SIZE / 64)
    context.translate(-5.5, 3.5)
    context.fill(path)
    context.restore()
  }

  static drawFooterLine(context, line, x, y, align, colors) {
    context.font = line.font
    context.fillStyle = colors[line.colorKey]
    const creditPrefixWidth = ChartImage.getCreditPrefixWidth(line.icons)
    if (!creditPrefixWidth) {
      context.textAlign = align
      context.fillText(line.text, x, y)
      return
    }
    const textWidth = context.measureText(line.text).width
    const startX = align === "right" ? x - creditPrefixWidth - textWidth : x
    line.icons.forEach((icon, index) => {
      ChartImage.drawCreditIcon(
        context,
        icon,
        startX + index * (ChartImage.CREDIT_ICON_SIZE + ChartImage.CREDIT_ICON_GAP),
        y,
        colors[line.colorKey],
      )
    })
    context.textAlign = align
    context.fillText(line.text, align === "right" ? x : startX + creditPrefixWidth, y)
  }

  createFooterColumns() {
    const title = getChartTitle(this.element)
    const description = getChartDescription(this.element)
    const sourceText = `Data source: ${this.getDataSourceLabels().join(" + ")}`
    return {
      left: [
        {
          text: title,
          fontSize: ChartImage.TITLE_FONT_SIZE,
          fontWeight: 650,
          colorKey: "text",
        },
        {
          text: description,
          fontSize: ChartImage.DESCRIPTION_FONT_SIZE,
          fontWeight: 400,
          colorKey: "muted",
        },
      ],
      right: [
        {
          text: sourceText,
          fontSize: ChartImage.ATTRIBUTION_FONT_SIZE,
          fontWeight: 500,
          colorKey: "muted",
          wrapAfterColon: true,
        },
        {
          text: ChartImage.CREDIT_TEXT,
          fontSize: ChartImage.ATTRIBUTION_FONT_SIZE,
          fontWeight: 500,
          colorKey: "muted",
          icons: ChartImage.CREDIT_ICONS,
        },
      ],
    }
  }

  static wrapCellText(context, cell, maxWidth) {
    if (!cell.wrapAfterColon) return ChartImage.wrapText(context, cell.text, maxWidth)
    const colonIndex = cell.text.indexOf(":")
    if (colonIndex === -1) {
      throw new Error(`Missing colon in wrapped text: ${cell.text}`)
    }
    if (context.measureText(cell.text).width <= maxWidth) return [cell.text]
    const label = cell.text.slice(0, colonIndex + 1)
    const remainder = cell.text.slice(colonIndex + 1).trim()
    return [label, ...ChartImage.wrapText(context, remainder, maxWidth)]
  }

  static layoutCell(context, cell, maxWidth, fontFamily) {
    const font = `${cell.fontWeight} ${cell.fontSize}px ${fontFamily}`
    context.font = font
    const lineHeight = Math.round(cell.fontSize * ChartImage.FOOTER_LINE_HEIGHT_RATIO)
    const creditPrefixWidth = ChartImage.getCreditPrefixWidth(cell.icons)
    const lines = ChartImage.wrapCellText(
      context,
      cell,
      Math.max(0, maxWidth - creditPrefixWidth),
    ).map((text, index) => ({
      text,
      font,
      lineHeight,
      colorKey: cell.colorKey,
      icons: index === 0 ? cell.icons : undefined,
    }))
    const lineGap = ChartImage.FOOTER_LINE_GAP
    const height = lines.length * lineHeight + Math.max(0, lines.length - 1) * lineGap
    return { lines, height }
  }

  static layoutColumn(context, cells, maxWidth, fontFamily) {
    const cellLayouts = cells.map((cell) =>
      ChartImage.layoutCell(context, cell, maxWidth, fontFamily),
    )
    const height =
      cellLayouts.reduce((sum, cellLayout) => sum + cellLayout.height, 0) +
      Math.max(0, cellLayouts.length - 1) * ChartImage.FOOTER_CELL_GAP
    return { cellLayouts, height }
  }

  createFooterLayout(fontFamily) {
    const columnGap = ChartImage.FOOTER_COLUMN_GAP
    const contentWidth = ChartImage.BASE_WIDTH - ChartImage.FOOTER_PADDING_X * 2
    const measureContext = document.createElement("canvas").getContext("2d")
    const columns = this.createFooterColumns()
    const rightContentWidth = Math.max(
      ...columns.right.map((cell) => {
        measureContext.font = `${cell.fontWeight} ${cell.fontSize}px ${fontFamily}`
        const creditPrefixWidth = ChartImage.getCreditPrefixWidth(cell.icons)
        if (!cell.wrapAfterColon) {
          return measureContext.measureText(cell.text).width + creditPrefixWidth
        }
        const colonIndex = cell.text.indexOf(":")
        if (colonIndex === -1) {
          return measureContext.measureText(cell.text).width + creditPrefixWidth
        }
        const labelWidth = measureContext.measureText(cell.text.slice(0, colonIndex + 1)).width
        const remainderWidth = measureContext.measureText(
          cell.text.slice(colonIndex + 1).trim(),
        ).width
        return creditPrefixWidth + Math.max(labelWidth, remainderWidth)
      }),
    )
    const rightColumnWidth = Math.min(
      contentWidth * 0.55,
      Math.max(rightContentWidth, contentWidth * 0.22),
    )
    const leftColumnWidth = Math.max(0, contentWidth - rightColumnWidth - columnGap)
    const leftColumn = ChartImage.layoutColumn(
      measureContext,
      columns.left,
      leftColumnWidth,
      fontFamily,
    )
    const rightColumn = ChartImage.layoutColumn(
      measureContext,
      columns.right,
      rightColumnWidth,
      fontFamily,
    )
    const contentHeight = Math.max(leftColumn.height, rightColumn.height)
    return {
      leftColumn,
      rightColumn,
      contentHeight,
      height: ChartImage.FOOTER_PADDING_TOP + contentHeight + ChartImage.FOOTER_PADDING_BOTTOM,
    }
  }

  static drawFooterColumn(context, column, x, y, align, colors) {
    let cursorY = y
    for (const cellLayout of column.cellLayouts) {
      let lineY = cursorY
      for (const line of cellLayout.lines) {
        ChartImage.drawFooterLine(context, line, x, lineY, align, colors)
        lineY += line.lineHeight + ChartImage.FOOTER_LINE_GAP
      }
      cursorY += cellLayout.height + ChartImage.FOOTER_CELL_GAP
    }
  }

  static renderWithoutDataZoom(chart, backgroundColor) {
    // Match ECharts getDataURL excludeComponents behavior.
    const ignoredViews = []
    chart.getModel().eachComponent({ mainType: "dataZoom" }, (componentModel) => {
      const view = chart._componentsMap[componentModel.__viewId]
      if (view?.group && !view.group.ignore) {
        ignoredViews.push(view)
        view.group.ignore = true
      }
    })
    try {
      return chart.getRenderedCanvas({
        pixelRatio: ChartImage.PIXEL_RATIO,
        backgroundColor,
      })
    } finally {
      ignoredViews.forEach((view) => {
        view.group.ignore = false
      })
    }
  }

  static prepareExportOption(option) {
    const baseOption = option.baseOption || option
    baseOption.textStyle = {
      ...(baseOption.textStyle || {}),
      fontFamily: getComputedStyle(document.body).fontFamily,
    }
    baseOption.animation = false
    baseOption.animationDuration = 0
    baseOption.animationDurationUpdate = 0
    const xAxis = Array.isArray(baseOption.xAxis) ? baseOption.xAxis[0] : baseOption.xAxis
    if (xAxis?.type === "category" && xAxis.boundaryGap === false) {
      const grids = Array.isArray(baseOption.grid)
        ? baseOption.grid
        : baseOption.grid
          ? [baseOption.grid]
          : []
      for (const grid of grids) {
        if (typeof grid.right === "number") grid.right += 24
      }
    }
    return option
  }

  renderChartCanvas(colors, width, height) {
    const builder = chartBuilders.get(this.id)
    if (!builder) {
      throw new Error(`Missing chart builder for ${this.id}`)
    }
    const container = document.createElement("div")
    container.style.position = "fixed"
    container.style.left = "-10000px"
    container.style.top = "0"
    container.style.width = `${width}px`
    container.style.height = `${height}px`
    container.style.pointerEvents = "none"
    container.style.visibility = "hidden"
    document.body.append(container)
    const chart = echarts.init(container, null, {
      renderer: "canvas",
      width,
      height,
      devicePixelRatio: 1,
    })
    try {
      const option = ChartImage.prepareExportOption(builder(colors, { width, height }))
      chart.setOption(option, true)
      if (LOCAL_TIMELINE_CHARTS.has(this.id)) {
        const storedRange = state.localTimelineRanges.get(this.id)
        if (storedRange) {
          chart.dispatchAction({
            type: "dataZoom",
            start: storedRange.start,
            end: storedRange.end,
          })
        }
      } else if (state.timelineMonthRange) {
        applyTimelineMonthRange(chart, state.timelineMonthRange)
      }
      const transitionBuilder = chartTransitionBuilders.get(this.id)
      if (transitionBuilder) applyStackTransitions(chart, transitionBuilder(colors))
      return ChartImage.renderWithoutDataZoom(chart, colors.surface)
    } finally {
      chart.dispose()
      container.remove()
    }
  }

  createCanvas() {
    const colors = getChartColors()
    const fontFamily = getComputedStyle(document.body).fontFamily
    const footer = this.createFooterLayout(fontFamily)
    const chartHeight = ChartImage.BASE_HEIGHT - footer.height
    const renderedCanvas = this.renderChartCanvas(colors, ChartImage.BASE_WIDTH, chartHeight)
    const canvas = document.createElement("canvas")
    canvas.width = ChartImage.WIDTH
    canvas.height = ChartImage.HEIGHT
    const context = canvas.getContext("2d")
    context.fillStyle = colors.surface
    context.fillRect(0, 0, canvas.width, canvas.height)
    context.drawImage(renderedCanvas, 0, 0)
    context.save()
    context.scale(ChartImage.PIXEL_RATIO, ChartImage.PIXEL_RATIO)
    context.textBaseline = "top"
    const footerTop = chartHeight + ChartImage.FOOTER_PADDING_TOP
    ChartImage.drawFooterColumn(
      context,
      footer.leftColumn,
      ChartImage.FOOTER_PADDING_X,
      footerTop,
      "left",
      colors,
    )
    ChartImage.drawFooterColumn(
      context,
      footer.rightColumn,
      ChartImage.BASE_WIDTH - ChartImage.FOOTER_PADDING_X,
      footerTop + footer.contentHeight - footer.rightColumn.height,
      "right",
      colors,
    )
    context.restore()
    return canvas
  }

  createUrl() {
    return this.createCanvas().toDataURL("image/png")
  }

  createFilename() {
    return `${this.id.replace(/^chart-/, "django-health-")}.png`
  }

  createBlob() {
    const binary = atob(this.createUrl().split(",")[1])
    const bytes = new Uint8Array(binary.length)
    for (let index = 0; index < binary.length; index += 1) {
      bytes[index] = binary.charCodeAt(index)
    }
    return new Blob([bytes], { type: "image/png" })
  }

  download() {
    const link = document.createElement("a")
    link.href = this.createUrl()
    link.download = this.createFilename()
    link.click()
  }
}

function createChartShareData(id, element) {
  const card = element.closest(".card")
  const head = card?.querySelector(".card-head")
  const heading = head?.querySelector("h3")
  const chartTitle = getChartTitle(element)
  const description = getChartDescription(element)
  const hash = card?.id ? `#${card.id}` : `#${heading?.id || id}`
  return {
    chartTitle,
    title: `${chartTitle} | django.health`,
    description,
    text: `${chartTitle}\n\n${description}`,
    url: createShareUrl(hash),
    hash,
  }
}

function supportsChartShare() {
  if (typeof navigator.share === "function" && typeof navigator.canShare === "function") {
    try {
      return navigator.canShare({
        files: [new File([], "chart.png", { type: "image/png" })],
      })
    } catch {
      return false
    }
  }
  return false
}

async function shareChart(id) {
  const element = document.getElementById(id)
  const chartImage = new ChartImage(id)
  const blob = chartImage.createBlob()
  const data = createChartShareData(id, element)
  const shareData = {
    title: data.title,
    text: `${data.text}\n\n${data.url}`,
    files: [
      new File([blob], chartImage.createFilename(), {
        type: "image/png",
      }),
    ],
  }
  try {
    if (navigator.canShare(shareData)) {
      await navigator.share(shareData)
      return
    }
    showToast("Chart share failed")
  } catch (error) {
    if (error?.name === "AbortError") return
    showToast("Chart share failed")
  }
}

function createChartActionButton(label, icon) {
  const button = document.createElement("button")
  button.type = "button"
  button.className = "chart-action"
  button.title = label
  button.setAttribute("aria-label", label)
  button.innerHTML = icon
  return button
}

function ensureChartActions(id) {
  const element = document.getElementById(id)
  const head = element?.closest(".card")?.querySelector(".card-head")
  if (!head || head.querySelector(`[data-chart-actions="${id}"]`)) return
  let actions = head.querySelector(":scope > .card-head-actions")
  if (!actions) {
    actions = document.createElement("div")
    actions.className = "card-head-actions"
    const first = head.firstElementChild
    const last = head.lastElementChild
    if (last && last !== first) actions.append(last)
    head.append(actions)
  }
  const toolbar = document.createElement("div")
  toolbar.className = "chart-toolbar"
  toolbar.dataset.chartActions = id
  if (supportsChartShare()) {
    const shareButton = createChartActionButton(
      "Share chart",
      '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 16V4m0 0L8 8m4-4 4 4M5 14v4a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-4" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    )
    shareButton.addEventListener("click", async () => {
      await shareChart(id)
    })
    toolbar.append(shareButton)
  }
  const copyImageButton = createChartActionButton(
    "Copy chart image",
    '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2" stroke="currentColor" stroke-width="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  )
  copyImageButton.addEventListener("click", async () => {
    const blob = new ChartImage(id).createBlob()
    try {
      await navigator.clipboard.write([new ClipboardItem({ "image/png": blob })])
      showToast("Chart image copied")
    } catch {
      showToast("Image copy failed")
    }
  })
  const saveButton = createChartActionButton(
    "Download chart image",
    '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 3v12m0 0 4.5-4.5M12 15l-4.5-4.5M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  )
  saveButton.addEventListener("click", () => {
    new ChartImage(id).download()
  })
  toolbar.append(copyImageButton, saveButton)
  actions.append(toolbar)
}

function calculateDefaultZoomStart(dates, monthsBack) {
  if (!dates || dates.length <= monthsBack) return 0
  return ((dates.length - monthsBack) / dates.length) * 100
}

function createZoomBase(colors, start, options) {
  const zoom = options || {}
  const minValueSpan = zoom.minValueSpan === undefined ? 6 : zoom.minValueSpan
  return [
    {
      type: "inside",
      start,
      end: 100,
      ...(minValueSpan == null ? {} : { minValueSpan }),
    },
    {
      type: "slider",
      start,
      end: 100,
      height: zoom.height || 14,
      bottom: zoom.bottom === undefined ? 4 : zoom.bottom,
      borderRadius: 4,
      borderColor: colors.border,
      backgroundColor: colors.surface,
      fillerColor: rgba(colors.green, 0.14),
      handleIcon: "circle",
      handleSize: "120%",
      handleStyle: { color: colors.green, borderColor: colors.surface, borderWidth: 2 },
      moveHandleSize: 0,
      showDetail: false,
      dataBackground: {
        lineStyle: { color: colors.border },
        areaStyle: { color: rgba(colors.slate, 0.12) },
      },
      selectedDataBackground: {
        lineStyle: { color: colors.green },
        areaStyle: { color: rgba(colors.green, 0.18) },
      },
    },
  ]
}

function formatAxisTooltip(tooltipItems) {
  if (!tooltipItems || !tooltipItems.length) return ""
  const header = `<div style="font-weight:750;margin-bottom:6px">${escapeHtml(tooltipItems[0].axisValue)}</div>`
  const rows = tooltipItems
    .map((item) => {
      const value = item.value == null ? "n/a" : formatCount(item.value)
      return `<div style="display:flex;align-items:center;justify-content:space-between;gap:18px;min-width:160px"><span>${item.marker}${escapeHtml(item.seriesName)}</span><b>${value}</b></div>`
    })
    .join("")
  return header + rows
}

function createEmptyChartOption(colors, message) {
  return {
    title: {
      text: message,
      left: "center",
      top: "middle",
      textStyle: { color: colors.muted, fontSize: 13, fontWeight: 500 },
    },
  }
}

function createResponsiveOption(baseOption, media) {
  return media?.length ? { baseOption, media } : baseOption
}

function createWaterfallLabelMedia() {
  return [
    {
      query: { minWidth: 561, maxWidth: 1020 },
      option: {
        xAxis: { axisLabel: { width: 80, overflow: "break", lineHeight: 12 } },
      },
    },
    {
      query: { maxWidth: 560 },
      option: {
        grid: { bottom: 6 },
        xAxis: { axisLabel: { rotate: 35, fontSize: 9, margin: 6 } },
      },
    },
  ]
}

function createFlowOption(colors, monthly, options) {
  const flowOptions = options || {}
  const dates = monthly.dates || []
  const series = [
    {
      name: "Opened",
      type: "bar",
      data: monthly.opened || [],
      barMaxWidth: 12,
      itemStyle: { color: colors.green },
      emphasis: { focus: "series" },
    },
    {
      name: "Closed",
      type: "bar",
      data: monthly.closed || [],
      barMaxWidth: 12,
      itemStyle: { color: colors.coral },
      emphasis: { focus: "series" },
    },
    {
      name: "Open backlog",
      type: "line",
      yAxisIndex: 1,
      data: monthly.open_total || [],
      smooth: true,
      symbol: "none",
      lineStyle: { width: 2.5, color: colors.slate },
      itemStyle: { color: colors.slate },
      areaStyle: { color: rgba(colors.slate, 0.07) },
    },
  ]
  return {
    animationDuration: 500,
    grid: { left: 10, right: 12, top: 36, bottom: 54, containLabel: true },
    legend: createLegendBase(colors),
    tooltip: {
      ...createTooltipBase(colors, "axis"),
      formatter: formatAxisTooltip,
    },
    xAxis: {
      type: "category",
      data: dates,
      boundaryGap: true,
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: { color: colors.muted, fontSize: 11, hideOverlap: true },
    },
    yAxis: [
      {
        type: "value",
        ...createAxisBase(colors),
        axisLabel: {
          color: colors.muted,
          fontSize: 11,
          formatter: (value) => formatCompactCount(value),
        },
      },
      {
        type: "value",
        position: "right",
        ...createAxisBase(colors),
        splitLine: { show: false },
        axisLabel: {
          color: colors.muted,
          fontSize: 11,
          formatter: (value) => formatCompactCount(value),
        },
      },
    ],
    dataZoom: createZoomBase(
      colors,
      calculateDefaultZoomStart(dates, flowOptions.monthsBack || 12),
    ),
    series: addTimelineMarkers(series, colors, flowOptions.releases, dates),
  }
}

function createCveOption(colors, cves, releases) {
  const monthly = cves?.monthly || { dates: [] }
  const dates = monthly.dates || []
  if (!dates.length) return createEmptyChartOption(colors, "The chart has no CVE advisory data.")
  const advisoriesByMonth = new Map()
  for (const advisory of cves.advisories || []) {
    const month = String(advisory.published_on || "").slice(0, 7)
    if (!month) continue
    if (!advisoriesByMonth.has(month)) advisoriesByMonth.set(month, [])
    advisoriesByMonth.get(month).push(advisory)
  }
  return {
    animationDuration: 500,
    grid: { left: 10, right: 12, top: 36, bottom: 50, containLabel: true },
    legend: createLegendBase(colors),
    tooltip: {
      ...createTooltipBase(colors, "axis"),
      formatter(tooltipItems) {
        if (!tooltipItems || !tooltipItems.length) return ""
        const month = tooltipItems[0].axisValue
        const advisories = advisoriesByMonth.get(month) || []
        const header = `<div style="font-weight:750;margin-bottom:6px">${escapeHtml(month)}</div>`
        if (!advisories.length) {
          return `${header}<div style="color:${colors.muted}">No advisories were published.</div>`
        }
        const rows = advisories.map((advisory) => `<div>${escapeHtml(advisory.cve)}</div>`).join("")
        return `${header}<div style="margin-bottom:4px"><b>${formatCount(advisories.length)}</b> advisories</div>${rows}`
      },
    },
    xAxis: {
      type: "category",
      data: dates,
      boundaryGap: true,
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: { color: colors.muted, fontSize: 11, hideOverlap: true },
    },
    yAxis: {
      type: "value",
      min: 0,
      minInterval: 1,
      ...createAxisBase(colors),
      axisLabel: {
        color: colors.muted,
        fontSize: 11,
        formatter: (value) => formatCompactCount(value),
      },
    },
    dataZoom: createZoomBase(colors, calculateDefaultZoomStart(dates, 12)),
    series: addTimelineMarkers(
      [
        {
          name: "Advisories published",
          type: "bar",
          data: monthly.published || [],
          barMaxWidth: 14,
          itemStyle: { color: colors.coral },
          emphasis: { focus: "series" },
        },
      ],
      colors,
      releases,
      dates,
    ),
  }
}

function createNotSecurityOption(colors, notSecurity, releases) {
  const monthly = notSecurity?.monthly || { dates: [] }
  const dates = monthly.dates || []
  if (!dates.length)
    return createEmptyChartOption(colors, "The chart has no not-security ticket data.")
  const opened = monthly.opened || []
  const fixed = monthly.fixed || []
  const closedOther = monthly.closed_other || []
  const openTotal = monthly.open_total || []
  const placeholderValues = []
  const backlogIncreaseValues = []
  const backlogDecreaseValues = []
  for (let index = 0; index < dates.length; index += 1) {
    if (opened[index] == null && openTotal[index] == null) {
      placeholderValues.push(null)
      backlogIncreaseValues.push(null)
      backlogDecreaseValues.push(null)
      continue
    }
    const openedCount = opened[index] || 0
    const closedCount = (fixed[index] || 0) + (closedOther[index] || 0)
    const netChange = openedCount - closedCount
    const startBacklog = index > 0 ? (openTotal[index - 1] ?? 0) : 0
    const endBacklog = openTotal[index] ?? startBacklog + netChange
    placeholderValues.push(Math.min(startBacklog, endBacklog))
    backlogIncreaseValues.push(netChange > 0 ? netChange : null)
    backlogDecreaseValues.push(netChange < 0 ? -netChange : null)
  }
  const openBacklogIndex = dates.length
  const openBacklog = openTotal[dates.length - 1] ?? 0
  const openBacklogValues = dates.map(() => null)
  placeholderValues.push(0)
  backlogIncreaseValues.push(null)
  backlogDecreaseValues.push(null)
  openBacklogValues.push(openBacklog)
  const xAxisCategories = [...dates, "Open backlog"]
  const series = [
    {
      name: "Placeholder",
      type: "bar",
      stack: "backlog",
      data: placeholderValues,
      itemStyle: { color: "transparent" },
      emphasis: { itemStyle: { color: "transparent" } },
      tooltip: { show: false },
      silent: true,
    },
    {
      name: "Backlog increase",
      type: "bar",
      stack: "backlog",
      data: backlogIncreaseValues,
      barMaxWidth: 12,
      itemStyle: { color: colors.blue },
      label: {
        show: true,
        position: "top",
        color: colors.muted,
        fontSize: 10,
        formatter: (tooltipItems) => (tooltipItems.value ? formatCount(tooltipItems.value) : ""),
      },
      labelLayout: { hideOverlap: true },
      emphasis: { focus: "series" },
    },
    {
      name: "Backlog decrease",
      type: "bar",
      stack: "backlog",
      data: backlogDecreaseValues,
      barMaxWidth: 12,
      itemStyle: { color: colors.green },
      label: {
        show: true,
        position: "bottom",
        color: colors.muted,
        fontSize: 10,
        formatter: (tooltipItems) => (tooltipItems.value ? formatCount(tooltipItems.value) : ""),
      },
      labelLayout: { hideOverlap: true },
      emphasis: { focus: "series" },
    },
    {
      name: "Open backlog",
      type: "bar",
      stack: "backlog",
      data: openBacklogValues,
      barMaxWidth: 12,
      itemStyle: { color: colors.slate },
      label: {
        show: true,
        position: "top",
        color: colors.muted,
        fontSize: 10,
        formatter: (tooltipItems) => (tooltipItems.value ? formatCount(tooltipItems.value) : ""),
      },
      labelLayout: { hideOverlap: true },
      emphasis: { focus: "series" },
    },
  ]
  return {
    animationDuration: 500,
    grid: { left: 10, right: 12, top: 36, bottom: 54, containLabel: true },
    legend: {
      ...createLegendBase(colors),
      data: ["Backlog increase", "Backlog decrease", "Open backlog"],
    },
    tooltip: {
      ...createTooltipBase(colors, "axis"),
      formatter(tooltipItems) {
        if (!tooltipItems || !tooltipItems.length) return ""
        const index = tooltipItems[0].dataIndex
        if (index === openBacklogIndex) {
          return `<div style="font-weight:750;margin-bottom:4px">Open backlog</div><b>${formatCount(openBacklog)}</b> open tickets`
        }
        if (opened[index] == null && openTotal[index] == null) {
          return `<div style="font-weight:750;margin-bottom:4px">${escapeHtml(tooltipItems[0].axisValue)}</div><div style="color:${colors.muted}">This month has no not-security ticket data.</div>`
        }
        const openedCount = opened[index] || 0
        const fixedCount = fixed[index] || 0
        const closedOtherCount = closedOther[index] || 0
        const netChange = openedCount - fixedCount - closedOtherCount
        const netChangeLabel =
          netChange === 0
            ? formatCount(0)
            : `${netChange > 0 ? "+" : "-"}${formatCount(Math.abs(netChange))}`

        function createMarker(color) {
          return `<span style="display:inline-block;width:9px;height:9px;border-radius:2px;background:${color};margin-right:6px"></span>`
        }

        return `<div style="font-weight:750;margin-bottom:6px">${escapeHtml(tooltipItems[0].axisValue)}</div>
          <div style="display:flex;justify-content:space-between;gap:18px"><span>${createMarker(colors.blue)}Opened</span><b>${formatCount(openedCount)}</b></div>
          <div style="display:flex;justify-content:space-between;gap:18px"><span>${createMarker(colors.green)}Fixed closures</span><b>${formatCount(fixedCount)}</b></div>
          <div style="display:flex;justify-content:space-between;gap:18px"><span>${createMarker(colors.coral)}Other closures</span><b>${formatCount(closedOtherCount)}</b></div>
          <div style="display:flex;justify-content:space-between;gap:18px"><span>Net change</span><b>${netChangeLabel}</b></div>
          <div style="display:flex;justify-content:space-between;gap:18px"><span>${createMarker(colors.slate)}Open backlog</span><b>${openTotal[index] == null ? "n/a" : formatCount(openTotal[index])}</b></div>`
      },
    },
    xAxis: {
      type: "category",
      data: xAxisCategories,
      boundaryGap: true,
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: {
        color: colors.muted,
        fontSize: 11,
        hideOverlap: true,
        formatter: (value) => (value === "Open backlog" ? "Open\nbacklog" : value),
      },
    },
    yAxis: {
      type: "value",
      min: 0,
      minInterval: 1,
      ...createAxisBase(colors),
      axisLabel: {
        color: colors.muted,
        fontSize: 11,
        formatter: (value) => formatCompactCount(value),
      },
    },
    dataZoom: createZoomBase(colors, calculateDefaultZoomStart(xAxisCategories, 12)),
    series: addTimelineMarkers(series, colors, releases, dates),
  }
}

function createSecurityWorkOption(colors, security, releases) {
  const cvesMonthly = security?.cves?.monthly || { dates: [] }
  const notSecurityMonthly = security?.trac_not_security?.monthly || { dates: [] }
  const dates = cvesMonthly.dates || []
  if (!dates.length) {
    return createEmptyChartOption(colors, "No security work data is available")
  }
  const definitions = [
    { name: "CVE advisories", key: "published", source: cvesMonthly, color: colors.coral },
    {
      name: "Not-security tickets",
      key: "opened",
      source: notSecurityMonthly,
      color: colors.purple,
    },
  ]
  return {
    animationDuration: 500,
    grid: { left: 10, right: 14, top: 36, bottom: 50, containLabel: true },
    legend: createLegendBase(colors),
    tooltip: {
      ...createTooltipBase(colors, "axis"),
      formatter(tooltipItems) {
        if (!tooltipItems || !tooltipItems.length) return ""
        const visibleItems = tooltipItems.filter((item) => item.value != null)
        if (!visibleItems.length) {
          return `<div style="font-weight:750;margin-bottom:4px">${escapeHtml(tooltipItems[0].axisValue)}</div><div style="color:${colors.muted}">No security work data</div>`
        }
        const total = visibleItems.reduce((sum, item) => sum + (item.value || 0), 0)
        const rows = visibleItems
          .map(
            (item) =>
              `<div style="display:flex;align-items:center;justify-content:space-between;gap:18px;min-width:220px"><span>${item.marker}${escapeHtml(item.seriesName)}</span><b>${formatCount(item.value || 0)}</b></div>`,
          )
          .join("")
        return `<div style="font-weight:750;margin-bottom:6px">${escapeHtml(tooltipItems[0].axisValue)}</div>${rows}<div style="display:flex;justify-content:space-between;gap:18px;margin-top:4px"><span>Total</span><b>${formatCount(total)}</b></div>`
      },
    },
    xAxis: {
      type: "category",
      data: dates,
      boundaryGap: true,
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: { color: colors.muted, fontSize: 11, hideOverlap: true },
    },
    yAxis: {
      type: "value",
      min: 0,
      minInterval: 1,
      ...createAxisBase(colors),
      axisLabel: {
        color: colors.muted,
        fontSize: 11,
        formatter: (value) => formatCompactCount(value),
      },
    },
    dataZoom: createZoomBase(colors, calculateDefaultZoomStart(dates, 12)),
    series: addTimelineMarkers(
      definitions.map((definition) => ({
        name: definition.name,
        type: "bar",
        stack: "security",
        data: definition.source[definition.key] || [],
        barMaxWidth: 14,
        itemStyle: { color: definition.color },
        emphasis: { focus: "series" },
      })),
      colors,
      releases,
      dates,
    ),
  }
}

function createPullRequestOutcomesOption(colors, monthly, releases) {
  const dates = monthly.dates || []
  return {
    animationDuration: 500,
    grid: { left: 10, right: 12, top: 36, bottom: 50, containLabel: true },
    legend: createLegendBase(colors),
    tooltip: {
      ...createTooltipBase(colors, "axis"),
      formatter: formatAxisTooltip,
    },
    xAxis: {
      type: "category",
      data: dates,
      boundaryGap: true,
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: { color: colors.muted, fontSize: 11, hideOverlap: true },
    },
    yAxis: {
      type: "value",
      ...createAxisBase(colors),
      axisLabel: {
        color: colors.muted,
        fontSize: 11,
        formatter: (value) => formatCompactCount(value),
      },
    },
    dataZoom: createZoomBase(colors, calculateDefaultZoomStart(dates, 12)),
    series: addTimelineMarkers(
      [
        {
          name: "Merged",
          type: "bar",
          stack: "outcomes",
          data: monthly.resolved || [],
          barMaxWidth: 14,
          itemStyle: { color: colors.green },
          emphasis: { focus: "series" },
        },
        {
          name: "Closed without merge",
          type: "bar",
          stack: "outcomes",
          data: monthly.closed_without_merge || [],
          barMaxWidth: 14,
          itemStyle: { color: colors.coral },
          emphasis: { focus: "series" },
        },
      ],
      colors,
      releases,
      dates,
    ),
  }
}

function collectMonthDates(seriesList) {
  const set = new Set()
  seriesList.forEach((series) => {
    ;(series.dates || []).forEach((item) => set.add(item))
  })
  return [...set].sort()
}

function alignValues(dates, sourceDates, values) {
  const map = new Map()
  ;(sourceDates || []).forEach((key, index) => map.set(key, values[index]))
  return dates.map((key) => (map.has(key) ? map.get(key) : null))
}

function alignMonthly(monthly, months) {
  const source = monthly || {}
  const sourceMonths = source.dates || []
  const aligned = { ...source, dates: months }
  for (const [key, values] of Object.entries(source)) {
    if (key === "dates" || !Array.isArray(values)) continue
    aligned[key] = alignValues(months, sourceMonths, values)
  }
  return aligned
}

function alignFellowshipMonthly(fellowship, months) {
  const monthly = fellowship?.monthly || {}
  const sourceMonths = monthly.dates || []
  const aligned = { ...monthly, dates: months }
  const seriesKeys = ["pull_requests_reviewed", "trac_tickets_triaged", "security_work"]
  for (const key of seriesKeys) {
    aligned[key] = alignValues(months, sourceMonths, monthly[key] || [])
  }
  return aligned
}

function addTimelineMarkers(seriesList, colors, releases, dates) {
  if (!seriesList.length) return seriesList
  const months = new Set(dates || [])
  const ongoingMonth = dates?.at(-1)
  const ongoingIndex = dates ? dates.length - 1 : -1
  const markers = (releases || [])
    .filter((release) => release.type === "feature" && months.has(release.date.slice(0, 7)))
    .map((release) => ({
      name: release.version,
      xAxis: release.date.slice(0, 7),
    }))
  if (ongoingMonth) {
    markers.push({
      name: "In progress",
      xAxis: ongoingMonth,
      lineStyle: { color: rgba(colors.slate, 0.65), width: 1, type: "dotted" },
    })
  }
  if (!markers.length) return seriesList
  const hasBars = seriesList.some((series) => series.type === "bar")
  const ongoingArea = ongoingMonth
    ? {
        silent: true,
        itemStyle: { color: rgba(colors.slate, 0.14) },
        data: [
          [
            { xAxis: hasBars ? ongoingIndex - 0.5 : Math.max(0, ongoingIndex - 1) },
            { xAxis: hasBars ? ongoingIndex + 0.5 : ongoingIndex },
          ],
        ],
      }
    : null
  return [
    {
      ...seriesList[0],
      markLine: {
        silent: true,
        symbol: "none",
        animation: false,
        lineStyle: { color: rgba(colors.purple, 0.55), width: 1, type: "dashed" },
        label: {
          show: true,
          position: "insideEndTop",
          distance: 4,
          color: colors.muted,
          fontSize: 9,
          fontWeight: 650,
          formatter: "{b}",
        },
        emphasis: { disabled: true },
        data: markers,
      },
      ...(ongoingArea ? { markArea: ongoingArea } : {}),
    },
    ...seriesList.slice(1),
  ]
}

function collectTimelineMonths(data) {
  const seriesList = [
    data?.trac?.monthly,
    data?.github?.django?.monthly,
    data?.github?.org?.monthly,
    data?.github?.org?.other?.monthly,
    data?.github?.django?.reviews?.monthly,
    data?.github?.django?.ai?.monthly,
    data?.security?.cves?.monthly,
    data?.security?.trac_not_security?.monthly,
  ].filter(Boolean)
  const sorted = collectMonthDates(seriesList)
  if (!sorted.length) return []
  const [startYear, startMonth] = sorted[0].split("-").map(Number)
  const [endYear, endMonth] = sorted[sorted.length - 1].split("-").map(Number)
  const months = []
  let year = startYear
  let month = startMonth
  while (year < endYear || (year === endYear && month <= endMonth)) {
    months.push(`${String(year).padStart(4, "0")}-${String(month).padStart(2, "0")}`)
    month += 1
    if (month === 13) {
      year += 1
      month = 1
    }
  }
  return months
}

function getDefaultTimelineMonthRange() {
  if (!state.timelineMonths?.length) return null
  return {
    startMonth: state.timelineMonths[Math.max(0, state.timelineMonths.length - 12)],
    endMonth: state.timelineMonths.at(-1),
  }
}

function getTimelineMonthRangeFromUrl() {
  if (!state.timelineMonths?.length) return null
  const searchParams = new URLSearchParams(globalThis.location.search)
  const startValue = searchParams.get(TIMELINE_START_PARAM)
  const endValue = searchParams.get(TIMELINE_END_PARAM)
  if (!startValue || !endValue) return null
  const firstMonth = state.timelineMonths[0]
  const lastMonth = state.timelineMonths.at(-1)

  function clampMonth(value) {
    if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(value)) return null
    if (value < firstMonth) return firstMonth
    if (value > lastMonth) return lastMonth
    return value
  }

  const startMonth = clampMonth(startValue)
  const endMonth = clampMonth(endValue)
  if (!startMonth || !endMonth || startMonth > endMonth) return null
  if (startValue > lastMonth || endValue < firstMonth) return null
  return { startMonth, endMonth }
}

function isDefaultTimelineMonthRange(monthRange) {
  const defaultRange = getDefaultTimelineMonthRange()
  return (
    !!monthRange &&
    !!defaultRange &&
    monthRange.startMonth === defaultRange.startMonth &&
    monthRange.endMonth === defaultRange.endMonth
  )
}

function createShareParams() {
  const searchParams = new URLSearchParams(globalThis.location.search)
  if (!state.timelineMonthRange) return searchParams
  if (isDefaultTimelineMonthRange(state.timelineMonthRange)) {
    searchParams.delete(TIMELINE_START_PARAM)
    searchParams.delete(TIMELINE_END_PARAM)
  } else {
    searchParams.set(TIMELINE_START_PARAM, state.timelineMonthRange.startMonth)
    searchParams.set(TIMELINE_END_PARAM, state.timelineMonthRange.endMonth)
  }
  return searchParams
}

function createShareUrl(hash) {
  const url = new URL(globalThis.location.href)
  const query = createShareParams().toString()
  url.search = query ? `?${query}` : ""
  if (hash !== undefined) url.hash = hash
  return url.toString()
}

function updateTimelineUrl() {
  if (!globalThis.location.protocol.startsWith("http")) return
  const url = createShareUrl(globalThis.location.hash)
  if (url === globalThis.location.href) return
  globalThis.history.replaceState(null, "", url)
}

function scheduleTimelineUrlUpdate() {
  globalThis.clearTimeout(timelineUrlUpdateTimer)
  timelineUrlUpdateTimer = globalThis.setTimeout(() => {
    timelineUrlUpdateTimer = 0
    updateTimelineUrl()
  }, 150)
}

function flushTimelineUrlUpdate() {
  if (!timelineUrlUpdateTimer) return
  globalThis.clearTimeout(timelineUrlUpdateTimer)
  timelineUrlUpdateTimer = 0
  updateTimelineUrl()
}

function initializeTimelineState() {
  if (!state.data) return
  if (!state.timelineMonths) state.timelineMonths = collectTimelineMonths(state.data)
  if (!state.timelineMonthRange && state.timelineMonths.length) {
    state.timelineMonthRange = getTimelineMonthRangeFromUrl() || getDefaultTimelineMonthRange()
  }
}

function getTimelineTimestamp(month, isEndOfMonth) {
  const [year, monthNumber] = month.split("-").map(Number)
  return isEndOfMonth
    ? new Date(year, monthNumber, 0).getTime()
    : new Date(year, monthNumber - 1, 1).getTime()
}

function formatTimelineMonthKey(timestamp) {
  const date = new Date(timestamp)
  if (Number.isNaN(date.getTime())) return null
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`
}

function getTimelineMonthRange(chart) {
  const option = chart.getOption()
  const zoom = Array.isArray(option.dataZoom) ? option.dataZoom[0] : null
  if (!zoom) return null
  const xAxis = Array.isArray(option.xAxis) ? option.xAxis[0] : option.xAxis
  if (!xAxis) return null
  const { startValue, endValue } = zoom
  if (startValue == null || endValue == null) return null
  if (xAxis.type === "time") {
    const startTimestamp = Number(startValue)
    const endTimestamp = Number(endValue)
    if (!Number.isFinite(startTimestamp) || !Number.isFinite(endTimestamp)) return null
    const startMonth = formatTimelineMonthKey(startTimestamp)
    const endMonth = formatTimelineMonthKey(endTimestamp)
    if (!startMonth || !endMonth) return null
    return { startMonth, endMonth }
  }
  const months = xAxis.data || []
  if (!months.length) return null
  function resolveMonth(zoomValue) {
    let resolvedValue = null
    if (typeof zoomValue === "string" && months.includes(zoomValue)) {
      resolvedValue = zoomValue
    } else {
      const numericIndex = Number(zoomValue)
      if (!Number.isFinite(numericIndex)) return null
      const clampedIndex = Math.min(Math.max(Math.round(numericIndex), 0), months.length - 1)
      resolvedValue = String(months[clampedIndex])
    }
    if (/^\d{4}-\d{2}$/.test(resolvedValue)) return resolvedValue
    let monthIndex = months.indexOf(resolvedValue) - 1
    while (monthIndex >= 0 && !/^\d{4}-\d{2}$/.test(String(months[monthIndex]))) {
      monthIndex -= 1
    }
    return monthIndex >= 0 ? String(months[monthIndex]) : null
  }
  const startMonth = resolveMonth(startValue)
  const endMonth = resolveMonth(endValue)
  if (!startMonth || !endMonth) return null
  return { startMonth, endMonth }
}

function isTimelineMonthRangeAligned(chart, monthRange) {
  const option = chart.getOption()
  const zoom = Array.isArray(option.dataZoom) ? option.dataZoom[0] : null
  const xAxis = Array.isArray(option.xAxis) ? option.xAxis[0] : option.xAxis
  if (!zoom || !xAxis) return true
  if (xAxis.type === "time") {
    const extent = chart.getModel().getComponent("xAxis", 0)?.axis?.scale?.getExtent()
    const rangeStart = getTimelineTimestamp(monthRange.startMonth, false)
    const rangeEnd = getTimelineTimestamp(monthRange.endMonth, true)
    const startValue = extent ? Math.max(rangeStart, extent[0]) : rangeStart
    const endValue = extent ? Math.min(rangeEnd, extent[1]) : rangeEnd
    return Number(zoom.startValue) === startValue && Number(zoom.endValue) === endValue
  }
  const months = xAxis.data || []
  const startIndex = months.indexOf(monthRange.startMonth)
  let endIndex = months.indexOf(monthRange.endMonth)
  if (startIndex === -1 || endIndex === -1) return true
  while (endIndex + 1 < months.length && !/^\d{4}-\d{2}$/.test(String(months[endIndex + 1]))) {
    endIndex += 1
  }
  const denominator = Math.max(months.length - 1, 1)
  return (
    Math.abs(zoom.start - (startIndex / denominator) * 100) < 0.01 &&
    Math.abs(zoom.end - (endIndex / denominator) * 100) < 0.01
  )
}

function applyTimelineMonthRange(chart, monthRange) {
  if (!chart || !monthRange) return
  const option = chart.getOption()
  if (!Array.isArray(option.dataZoom) || !option.dataZoom.length) return
  const xAxis = Array.isArray(option.xAxis) ? option.xAxis[0] : option.xAxis
  if (!xAxis) return
  if (xAxis.type === "time") {
    chart.dispatchAction({
      type: "dataZoom",
      startValue: getTimelineTimestamp(monthRange.startMonth, false),
      endValue: getTimelineTimestamp(monthRange.endMonth, true),
    })
    return
  }
  const months = xAxis.data || []
  let endValue = monthRange.endMonth
  let endIndex = months.indexOf(monthRange.endMonth)
  while (
    endIndex !== -1 &&
    endIndex + 1 < months.length &&
    !/^\d{4}-\d{2}$/.test(String(months[endIndex + 1]))
  ) {
    endIndex += 1
    endValue = months[endIndex]
  }
  chart.dispatchAction({
    type: "dataZoom",
    startValue: monthRange.startMonth,
    endValue,
  })
}

function applyStoredTimelineMonthRange(chart) {
  if (!state.timelineMonthRange) return
  const option = chart.getOption()
  if (!Array.isArray(option.dataZoom) || !option.dataZoom.length) return
  state.isSynchronizingTimeline = true
  try {
    applyTimelineMonthRange(chart, state.timelineMonthRange)
  } finally {
    state.isSynchronizingTimeline = false
  }
}

function synchronizeTimeline(sourceChartId) {
  if (state.isSynchronizingTimeline) return null
  const chart = charts.get(sourceChartId)
  if (!chart) return null
  const monthRange = getTimelineMonthRange(chart)
  if (!monthRange) return null
  const rangeChanged =
    !state.timelineMonthRange ||
    state.timelineMonthRange.startMonth !== monthRange.startMonth ||
    state.timelineMonthRange.endMonth !== monthRange.endMonth
  state.timelineMonthRange = monthRange
  state.isSynchronizingTimeline = true
  try {
    if (!isTimelineMonthRangeAligned(chart, monthRange)) {
      applyTimelineMonthRange(chart, monthRange)
    }
    if (rangeChanged) {
      charts.forEach((otherChart, chartId) => {
        if (chartId === sourceChartId) return
        applyTimelineMonthRange(otherChart, monthRange)
      })
      scheduleTimelineUrlUpdate()
    }
  } finally {
    state.isSynchronizingTimeline = false
  }
  return monthRange
}

function formatTimelineMonthLabel(value) {
  if (!/^\d{4}-\d{2}$/.test(value)) return value
  const [year, month] = value.split("-").map(Number)
  return new Date(Date.UTC(year, month - 1, 1)).toLocaleDateString("en-GB", {
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  })
}

function getTimelineTooltip() {
  if (!timelineTooltipElement) {
    timelineTooltipElement = document.getElementById("chart-timeline-tooltip")
  }
  return timelineTooltipElement
}

function positionTimelineTooltip() {
  const tooltip = getTimelineTooltip()
  const chartId = activeTimelineDrag.chartId
  if (!tooltip || tooltip.hidden || !chartId) return
  const chartElement = document.getElementById(chartId)
  if (!chartElement) return
  const chartRect = chartElement.getBoundingClientRect()
  const tooltipRect = tooltip.getBoundingClientRect()
  const margin = 6
  const halfWidth = tooltipRect.width / 2
  const minX = chartRect.left + halfWidth + margin
  const maxX = chartRect.right - halfWidth - margin
  const tooltipX = Math.min(Math.max(activeTimelineDrag.pointerX, minX), maxX)
  const minY = chartRect.top + tooltipRect.height + margin
  const maxY = chartRect.bottom - margin
  const tooltipY = Math.min(Math.max(activeTimelineDrag.pointerY - 18, minY), maxY)
  tooltip.style.left = `${tooltipX}px`
  tooltip.style.top = `${tooltipY}px`
}

function updateTimelineTooltip(chartId, monthRange) {
  if (activeTimelineDrag.chartId !== chartId || !monthRange) return
  const chart = charts.get(chartId)
  const option = chart?.getOption()
  const zoom = Array.isArray(option?.dataZoom) ? option.dataZoom[0] : null
  if (zoom && Number.isFinite(zoom.start) && Number.isFinite(zoom.end)) {
    const startChanged =
      activeTimelineDrag.previousStartPercent != null &&
      Math.abs(zoom.start - activeTimelineDrag.previousStartPercent) > 0.001
    const endChanged =
      activeTimelineDrag.previousEndPercent != null &&
      Math.abs(zoom.end - activeTimelineDrag.previousEndPercent) > 0.001
    if (startChanged !== endChanged) {
      activeTimelineDrag.activeHandle = startChanged ? "start" : "end"
    } else if (startChanged) {
      const chartRect = document.getElementById(chartId)?.getBoundingClientRect()
      if (chartRect) {
        const pointerPercent =
          ((activeTimelineDrag.pointerX - chartRect.left) / chartRect.width) * 100
        activeTimelineDrag.activeHandle =
          Math.abs(pointerPercent - zoom.start) <= Math.abs(pointerPercent - zoom.end)
            ? "start"
            : "end"
      }
    }
    activeTimelineDrag.previousStartPercent = zoom.start
    activeTimelineDrag.previousEndPercent = zoom.end
  }
  if (!activeTimelineDrag.activeHandle) return
  const tooltip = getTimelineTooltip()
  if (!tooltip) return
  const value =
    activeTimelineDrag.activeHandle === "start" ? monthRange.startMonth : monthRange.endMonth
  tooltip.textContent = formatTimelineMonthLabel(value)
  tooltip.hidden = false
  positionTimelineTooltip()
}

function hideTimelineTooltip() {
  const tooltip = getTimelineTooltip()
  if (tooltip) tooltip.hidden = true
}

function startTimelineDrag(event) {
  if (event.pointerType === "mouse" && event.button !== 0) return
  const chartElement = event.target.closest?.(".chart")
  if (!chartElement?.id) return
  activeTimelineDrag.chartId = chartElement.id
  activeTimelineDrag.pointerId = event.pointerId
  activeTimelineDrag.pointerX = event.clientX
  activeTimelineDrag.pointerY = event.clientY
  activeTimelineDrag.activeHandle = null
  const option = charts.get(chartElement.id)?.getOption()
  const zoom = Array.isArray(option?.dataZoom) ? option.dataZoom[0] : null
  activeTimelineDrag.previousStartPercent = zoom && Number.isFinite(zoom.start) ? zoom.start : null
  activeTimelineDrag.previousEndPercent = zoom && Number.isFinite(zoom.end) ? zoom.end : null
}

function moveTimelineDrag(event) {
  if (activeTimelineDrag.pointerId !== event.pointerId) return
  activeTimelineDrag.pointerX = event.clientX
  activeTimelineDrag.pointerY = event.clientY
  positionTimelineTooltip()
}

function stopTimelineDrag(event) {
  if (activeTimelineDrag.pointerId !== event.pointerId) return
  activeTimelineDrag.chartId = null
  activeTimelineDrag.pointerId = null
  activeTimelineDrag.previousStartPercent = null
  activeTimelineDrag.previousEndPercent = null
  activeTimelineDrag.activeHandle = null
  hideTimelineTooltip()
  flushTimelineUrlUpdate()
}

function createContributorsOption(colors, data, releases) {
  const trac = data.trac.monthly
  const django = data.github.django.monthly
  const other = data.github.org.other.monthly
  const dates = collectMonthDates([trac, django, other])
  const definitions = [
    { name: "Trac", color: colors.green, source: trac },
    { name: "django/django", color: colors.blue, source: django },
    { name: "Other django repositories", color: colors.amber, source: other },
  ]
  const series = definitions.map((definition) => ({
    name: definition.name,
    type: "line",
    data: alignValues(dates, definition.source.dates, definition.source.contributors),
    smooth: true,
    symbol: "none",
    connectNulls: true,
    lineStyle: { width: 2.2, color: definition.color },
    itemStyle: { color: definition.color },
    emphasis: { focus: "series" },
  }))
  return {
    animationDuration: 500,
    grid: { left: 8, right: 14, top: 36, bottom: 50, containLabel: true },
    legend: createLegendBase(colors),
    tooltip: {
      ...createTooltipBase(colors, "axis"),
      formatter: formatAxisTooltip,
    },
    xAxis: {
      type: "category",
      data: dates,
      boundaryGap: false,
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: { color: colors.muted, fontSize: 11, hideOverlap: true },
    },
    yAxis: {
      type: "value",
      min: 0,
      ...createAxisBase(colors),
      axisLabel: {
        color: colors.muted,
        fontSize: 11,
        formatter: (value) => formatCompactCount(value),
      },
    },
    dataZoom: createZoomBase(colors, calculateDefaultZoomStart(dates, 12)),
    series: addTimelineMarkers(series, colors, releases, dates),
  }
}

function createReviewsOption(colors, reviews, releases) {
  const monthly = reviews?.monthly || { dates: [] }
  const dates = monthly.dates || []
  const definitions = [
    { name: "Django Fellows", key: "fellows", color: colors.amber },
    { name: "Django organization members", key: "org_members", color: colors.green },
    { name: "Other reviewers", key: "non_members", color: colors.blue },
  ]
  return {
    animationDuration: 500,
    grid: { left: 10, right: 14, top: 36, bottom: 50, containLabel: true },
    legend: createLegendBase(colors),
    tooltip: {
      ...createTooltipBase(colors, "axis"),
      formatter(tooltipItems) {
        if (!tooltipItems || !tooltipItems.length) return ""
        const visibleItems = tooltipItems.filter((item) => item.value != null)
        if (!visibleItems.length) {
          return `<div style="font-weight:750;margin-bottom:4px">${escapeHtml(tooltipItems[0].axisValue)}</div><div style="color:${colors.muted}">No review data</div>`
        }
        const total = visibleItems.reduce((sum, item) => sum + (item.value || 0), 0)
        const rows = visibleItems
          .map(
            (item) =>
              `<div style="display:flex;align-items:center;justify-content:space-between;gap:18px;min-width:220px"><span>${item.marker}${escapeHtml(item.seriesName)}</span><b>${formatCount(item.value || 0)}</b></div>`,
          )
          .join("")
        return `<div style="font-weight:750;margin-bottom:6px">${escapeHtml(tooltipItems[0].axisValue)}</div>${rows}<div style="display:flex;justify-content:space-between;gap:18px;margin-top:4px"><span>Total</span><b>${formatCount(total)}</b></div>`
      },
    },
    xAxis: {
      type: "category",
      data: dates,
      boundaryGap: true,
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: { color: colors.muted, fontSize: 11, hideOverlap: true },
    },
    yAxis: {
      type: "value",
      ...createAxisBase(colors),
      axisLabel: {
        color: colors.muted,
        fontSize: 11,
        formatter: (value) => formatCompactCount(value),
      },
    },
    dataZoom: createZoomBase(colors, calculateDefaultZoomStart(dates, 12)),
    series: addTimelineMarkers(
      definitions.map((definition, index) => ({
        name: definition.name,
        type: "bar",
        stack: "reviews",
        data: monthly[definition.key] || [],
        barMaxWidth: 14,
        itemStyle: {
          color: definition.color,
        },
        emphasis: { focus: "series" },
      })),
      colors,
      releases,
      dates,
    ),
  }
}

function createFellowshipWorkloadOption(colors, fellowship, releases) {
  const monthly = fellowship?.monthly || { dates: [] }
  const dates = monthly.dates || []
  if (!dates.length) {
    return createEmptyChartOption(colors, "No Django Fellowship workload data is available")
  }
  const definitions = [
    { name: "Pull requests reviewed", key: "pull_requests_reviewed", color: colors.amber },
    { name: "Trac tickets triaged", key: "trac_tickets_triaged", color: colors.blue },
    { name: "Security work", key: "security_work", color: colors.coral },
  ]
  return {
    animationDuration: 500,
    grid: { left: 10, right: 14, top: 36, bottom: 50, containLabel: true },
    legend: createLegendBase(colors),
    tooltip: {
      ...createTooltipBase(colors, "axis"),
      formatter(tooltipItems) {
        if (!tooltipItems || !tooltipItems.length) return ""
        const visibleItems = tooltipItems.filter((item) => item.value != null)
        if (!visibleItems.length) {
          return `<div style="font-weight:750;margin-bottom:4px">${escapeHtml(tooltipItems[0].axisValue)}</div><div style="color:${colors.muted}">No workload data</div>`
        }
        const rows = visibleItems
          .map(
            (item) =>
              `<div style="display:flex;align-items:center;justify-content:space-between;gap:18px;min-width:220px"><span>${item.marker}${escapeHtml(item.seriesName)}</span><b>${formatCount(item.value || 0)}</b></div>`,
          )
          .join("")
        return `<div style="font-weight:750;margin-bottom:6px">${escapeHtml(tooltipItems[0].axisValue)}</div>${rows}`
      },
    },
    xAxis: {
      type: "category",
      data: dates,
      boundaryGap: true,
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: { color: colors.muted, fontSize: 11, hideOverlap: true },
    },
    yAxis: {
      type: "value",
      min: 0,
      ...createAxisBase(colors),
      axisLabel: {
        color: colors.muted,
        fontSize: 11,
        formatter: (value) => formatCompactCount(value),
      },
    },
    dataZoom: createZoomBase(colors, calculateDefaultZoomStart(dates, 12)),
    series: addTimelineMarkers(
      definitions.map((definition) => ({
        name: definition.name,
        type: "bar",
        stack: "fellowship",
        data: monthly[definition.key] || [],
        barMaxWidth: 14,
        itemStyle: { color: definition.color },
        emphasis: { focus: "series" },
      })),
      colors,
      releases,
      dates,
    ),
  }
}

function createReviewersSubmittersOption(colors, django, releases) {
  const reviewsMonthly = django.reviews?.monthly || { dates: [] }
  const djangoMonthly = django.monthly || { dates: [] }
  const months = reviewsMonthly.dates || []
  if (!months.length) {
    return createEmptyChartOption(colors, "No reviewer history data is available")
  }
  const reviewerCounts = reviewsMonthly.reviewers || []
  const submitterCounts = alignValues(
    months,
    djangoMonthly.dates,
    djangoMonthly.pull_request_submitters || [],
  )
  const definitions = [
    { name: "Active reviewers", data: reviewerCounts, color: colors.green },
    { name: "Active code submitters", data: submitterCounts, color: colors.blue },
  ]
  const gapBaselineCounts = months.map((_, index) => {
    const reviewerCount = reviewerCounts[index]
    const submitterCount = submitterCounts[index]
    if (reviewerCount == null || submitterCount == null) return null
    return Math.min(reviewerCount, submitterCount)
  })
  const gapDifferenceCounts = months.map((_, index) => {
    const reviewerCount = reviewerCounts[index]
    const submitterCount = submitterCounts[index]
    if (reviewerCount == null || submitterCount == null) return null
    return Math.abs(submitterCount - reviewerCount)
  })
  const gapStackSeries = [
    {
      name: "Gap baseline",
      type: "line",
      stack: "gap",
      data: gapBaselineCounts,
      smooth: true,
      symbol: "none",
      silent: true,
      z: 1,
      lineStyle: { opacity: 0 },
      itemStyle: { opacity: 0 },
      areaStyle: { opacity: 0 },
      emphasis: { disabled: true },
      tooltip: { show: false },
      legendHoverLink: false,
    },
    {
      name: "Gap fill",
      type: "line",
      stack: "gap",
      data: gapDifferenceCounts,
      smooth: true,
      symbol: "none",
      silent: true,
      z: 1,
      lineStyle: { opacity: 0 },
      itemStyle: { opacity: 0 },
      areaStyle: { color: rgba(colors.amber, 0.22) },
      emphasis: { disabled: true },
      tooltip: { show: false },
      legendHoverLink: false,
    },
  ]
  return {
    animationDuration: 500,
    grid: { left: 8, right: 14, top: 36, bottom: 50, containLabel: true },
    legend: {
      ...createLegendBase(colors),
      data: definitions.map((definition) => definition.name),
    },
    tooltip: {
      ...createTooltipBase(colors, "axis"),
      formatter(tooltipItems) {
        if (!tooltipItems || !tooltipItems.length) return ""
        const index = tooltipItems[0].dataIndex
        const reviewerCount = reviewerCounts[index]
        const submitterCount = submitterCounts[index]
        const visibleDefinitions = definitions.filter(
          (definition) => definition.data[index] != null,
        )
        if (!visibleDefinitions.length) {
          return `<div style="font-weight:750;margin-bottom:4px">${escapeHtml(tooltipItems[0].axisValue)}</div><div style="color:${colors.muted}">No reviewer or submitter data</div>`
        }
        const rows = visibleDefinitions
          .map((definition) => {
            const item = tooltipItems.find(
              (tooltipItem) => tooltipItem.seriesName === definition.name,
            )
            const marker = item ? item.marker : ""
            return `<div style="display:flex;align-items:center;justify-content:space-between;gap:18px;min-width:200px"><span>${marker}${escapeHtml(definition.name)}</span><b>${formatCount(definition.data[index])}</b></div>`
          })
          .join("")
        let ratioRow = ""
        if (reviewerCount != null && submitterCount != null) {
          const submittersPerReviewer = reviewerCount
            ? formatRatio(submitterCount / reviewerCount)
            : "n/a"
          ratioRow = `<div style="display:flex;justify-content:space-between;gap:18px;margin-top:4px"><span>Submitters per reviewer</span><b>${submittersPerReviewer}</b></div>`
        }
        return `<div style="font-weight:750;margin-bottom:6px">${escapeHtml(tooltipItems[0].axisValue)}</div>${rows}${ratioRow}`
      },
    },
    xAxis: {
      type: "category",
      data: months,
      boundaryGap: false,
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: { color: colors.muted, fontSize: 11, hideOverlap: true },
    },
    yAxis: {
      type: "value",
      min: 0,
      ...createAxisBase(colors),
      axisLabel: {
        color: colors.muted,
        fontSize: 11,
        formatter: (value) => formatCompactCount(value),
      },
    },
    dataZoom: createZoomBase(colors, calculateDefaultZoomStart(months, 12)),
    series: [
      ...gapStackSeries,
      ...addTimelineMarkers(
        definitions.map((definition) => ({
          name: definition.name,
          type: "line",
          data: definition.data,
          smooth: true,
          symbol: "none",
          connectNulls: true,
          z: 3,
          lineStyle: { width: 2.2, color: definition.color },
          itemStyle: { color: definition.color },
          emphasis: { focus: "series" },
        })),
        colors,
        releases,
        months,
      ),
    ],
  }
}

function createAiShareSeries({ monthly }) {
  const totals = monthly.dates.map((_, index) => {
    const used = monthly.used[index]
    const notUsed = monthly.not_used[index]
    const undisclosed = monthly.undisclosed[index]
    if (used == null && notUsed == null && undisclosed == null) return null
    return (used || 0) + (notUsed || 0) + (undisclosed || 0)
  })

  function share(values) {
    return values.map((value, index) => (totals[index] ? (value / totals[index]) * 100 : null))
  }

  return {
    totals,
    used: share(monthly.used),
    not_used: share(monthly.not_used),
    undisclosed: share(monthly.undisclosed),
  }
}

function createAiOption(colors, ai, releases) {
  const monthly = ai?.monthly || { dates: [] }
  const dates = monthly.dates || []
  if (!dates.length) return createEmptyChartOption(colors, "No AI disclosure data is available")
  const usedValues = monthly.used || []
  const notUsedValues = monthly.not_used || []
  const undisclosedValues = monthly.undisclosed || []
  const shares = createAiShareSeries(ai)
  return {
    animationDuration: 500,
    grid: { left: 8, right: 14, top: 38, bottom: 50, containLabel: true },
    legend: createLegendBase(colors),
    tooltip: {
      ...createTooltipBase(colors, "axis"),
      formatter(tooltipItems) {
        if (!tooltipItems || !tooltipItems.length) return ""
        const index = tooltipItems[0].dataIndex
        const total = shares.totals[index]
        if (total == null) {
          return `<div style="font-weight:750;margin-bottom:4px">${escapeHtml(tooltipItems[0].axisValue)}</div><div style="color:${colors.muted}">No AI disclosure data</div>`
        }
        const used = usedValues[index] || 0
        const notUsed = notUsedValues[index] || 0
        const undisclosed = undisclosedValues[index] || 0

        function formatShare(value) {
          return total ? formatPercent(value / total) : "0%"
        }

        function markerFor(name) {
          const match = tooltipItems.find((item) => item.seriesName === name)
          return match ? match.marker : ""
        }

        const rows = [
          `<div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor("AI tools used")}AI tools used</span><b>${formatCount(used)}</b> (${formatShare(used)})</div>`,
          `<div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor("No AI tools")}No AI tools</span><b>${formatCount(notUsed)}</b> (${formatShare(notUsed)})</div>`,
          `<div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor("No disclosure")}No disclosure</span><b>${formatCount(undisclosed)}</b> (${formatShare(undisclosed)})</div>`,
          `<div style="display:flex;justify-content:space-between;gap:20px;margin-top:4px"><span>Total</span><b>${formatCount(total)}</b></div>`,
        ]
        return `<div style="font-weight:750;margin-bottom:6px">${escapeHtml(tooltipItems[0].axisValue)}</div>${rows.join("")}`
      },
    },
    xAxis: {
      type: "category",
      data: dates,
      boundaryGap: true,
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: { color: colors.muted, fontSize: 11, hideOverlap: true },
    },
    yAxis: {
      type: "value",
      min: 0,
      max: 100,
      ...createAxisBase(colors),
      axisLabel: {
        color: colors.muted,
        fontSize: 11,
        formatter: "{value}%",
      },
    },
    dataZoom: createZoomBase(colors, calculateDefaultZoomStart(dates, 12)),
    series: addTimelineMarkers(
      [
        {
          name: "AI tools used",
          type: "bar",
          stack: "prs",
          data: shares.used,
          barMaxWidth: 20,
          itemStyle: { color: colors.purple },
          emphasis: { focus: "series" },
        },
        {
          name: "No AI tools",
          type: "bar",
          stack: "prs",
          data: shares.not_used,
          barMaxWidth: 20,
          itemStyle: { color: colors.cyan },
          emphasis: { focus: "series" },
        },
        {
          name: "No disclosure",
          type: "bar",
          stack: "prs",
          data: shares.undisclosed,
          barMaxWidth: 20,
          itemStyle: { color: rgba(colors.slate, 0.35) },
          emphasis: { focus: "series" },
        },
      ],
      colors,
      releases,
      dates,
    ),
  }
}

function createPatchOption(colors, trac, releases) {
  const monthly = trac.monthly || { dates: [] }
  const dates = monthly.dates || []
  const withPatch = monthly.closed_with_patch || []
  const withoutPatch = monthly.closed_without_patch || []
  const shares = dates.map((_, index) => {
    const total = (withPatch[index] || 0) + (withoutPatch[index] || 0)
    return total ? Math.round(((withoutPatch[index] || 0) / total) * 1000) / 10 : null
  })
  return {
    animationDuration: 500,
    grid: { left: 8, right: 14, top: 36, bottom: 50, containLabel: true },
    legend: createLegendBase(colors),
    tooltip: {
      ...createTooltipBase(colors, "axis"),
      formatter(tooltipItems) {
        if (!tooltipItems || !tooltipItems.length) return ""
        const index = tooltipItems[0].dataIndex
        if (withPatch[index] == null && withoutPatch[index] == null) {
          return `<div style="font-weight:750;margin-bottom:4px">${escapeHtml(tooltipItems[0].axisValue)}</div><div style="color:${colors.muted}">No closed ticket data</div>`
        }
        const withCount = withPatch[index] || 0
        const withoutCount = withoutPatch[index] || 0
        const total = withCount + withoutCount
        const shareValue = total ? formatPercent(withoutCount / total) : "n/a"

        function markerFor(name) {
          const match = tooltipItems.find((item) => item.seriesName === name)
          return match ? match.marker : ""
        }

        return `<div style="font-weight:750;margin-bottom:6px">${escapeHtml(tooltipItems[0].axisValue)}</div>
            <div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor("With patch")}With patch</span><b>${formatCount(withCount)}</b></div>
            <div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor("Without patch")}Without patch</span><b>${formatCount(withoutCount)}</b></div>
            <div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor("Share without patch")}Share without patch</span><b>${shareValue}</b></div>`
      },
    },
    xAxis: {
      type: "category",
      data: dates,
      boundaryGap: true,
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: { color: colors.muted, fontSize: 11, hideOverlap: true },
    },
    yAxis: [
      {
        type: "value",
        min: 0,
        ...createAxisBase(colors),
        axisLabel: {
          color: colors.muted,
          fontSize: 11,
          formatter: (value) => formatCompactCount(value),
        },
      },
      {
        type: "value",
        position: "right",
        min: 0,
        max: 100,
        ...createAxisBase(colors),
        splitLine: { show: false },
        axisLabel: {
          color: colors.muted,
          fontSize: 11,
          formatter: "{value}%",
        },
      },
    ],
    dataZoom: createZoomBase(colors, calculateDefaultZoomStart(dates, 12)),
    series: addTimelineMarkers(
      [
        {
          name: "With patch",
          type: "bar",
          stack: "closed",
          data: withPatch,
          barMaxWidth: 14,
          itemStyle: { color: colors.green },
          emphasis: { focus: "series" },
        },
        {
          name: "Without patch",
          type: "bar",
          stack: "closed",
          data: withoutPatch,
          barMaxWidth: 14,
          itemStyle: { color: colors.coral },
          emphasis: { focus: "series" },
        },
        {
          name: "Share without patch",
          type: "line",
          yAxisIndex: 1,
          data: shares,
          smooth: true,
          symbol: "none",
          lineStyle: { width: 2.2, color: colors.slate },
          itemStyle: { color: colors.slate },
        },
      ],
      colors,
      releases,
      dates,
    ),
  }
}

function createResolutionOption(colors, trac, releases) {
  const dates = trac.monthly.dates || []
  const rows = trac.resolution_monthly || []
  const palette = {
    fixed: colors.green,
    invalid: colors.slate,
    duplicate: colors.amber,
    wontfix: colors.coral,
    worksforme: colors.cyan,
    needsinfo: colors.purple,
    needsnewfeatureprocess: colors.blue,
    unset: colors.indigo,
  }
  const resolutionLabels = {
    fixed: "Fixed",
    invalid: "Invalid",
    duplicate: "Duplicate",
    wontfix: "Won't fix",
    worksforme: "Works for me",
    needsinfo: "Needs info",
    needsnewfeatureprocess: "Needs new feature",
    unset: "Unset",
  }
  const series = rows.map((row, index) => ({
    name: resolutionLabels[row.resolution] || row.resolution,
    type: "bar",
    stack: "resolutions",
    data: row.data,
    barMaxWidth: 14,
    itemStyle: {
      color: palette[row.resolution] || colors.slate,
    },
    emphasis: { focus: "series" },
  }))
  return {
    animationDuration: 500,
    grid: { left: 8, right: 14, top: 36, bottom: 50, containLabel: true },
    legend: createLegendBase(colors),
    tooltip: {
      ...createTooltipBase(colors, "axis"),
      formatter(tooltipItems) {
        if (!tooltipItems || !tooltipItems.length) return ""
        const visibleItems = tooltipItems.filter((item) => item.value != null)
        if (!visibleItems.length) {
          return `<div style="font-weight:750;margin-bottom:4px">${escapeHtml(tooltipItems[0].axisValue)}</div><div style="color:${colors.muted}">No closure data</div>`
        }
        const total = visibleItems.reduce((sum, item) => sum + (item.value || 0), 0)
        const rows = visibleItems
          .map(
            (item) =>
              `<div style="display:flex;align-items:center;justify-content:space-between;gap:18px;min-width:170px"><span>${item.marker}${escapeHtml(item.seriesName)}</span><b>${formatCount(item.value || 0)}</b></div>`,
          )
          .join("")
        return `<div style="font-weight:750;margin-bottom:6px">${escapeHtml(tooltipItems[0].axisValue)}</div>${rows}<div style="display:flex;justify-content:space-between;gap:18px;margin-top:4px"><span>Total</span><b>${formatCount(total)}</b></div>`
      },
    },
    xAxis: {
      type: "category",
      data: dates,
      boundaryGap: true,
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: { color: colors.muted, fontSize: 11, hideOverlap: true },
    },
    yAxis: {
      type: "value",
      ...createAxisBase(colors),
      axisLabel: {
        color: colors.muted,
        fontSize: 11,
        formatter: (value) => formatCompactCount(value),
      },
    },
    dataZoom: createZoomBase(colors, calculateDefaultZoomStart(dates, 12)),
    series: addTimelineMarkers(series, colors, releases, dates),
  }
}

function createOpenTypeOption(colors, summary) {
  const entries = Object.entries(summary.open_by_type || {}).sort((a, b) => b[1] - a[1])
  const total = entries.reduce((sum, entry) => sum + entry[1], 0)
  return createResponsiveOption(
    {
      tooltip: {
        ...createTooltipBase(colors, "item"),
        formatter: (tooltipItems) =>
          `${tooltipItems.marker}${escapeHtml(tooltipItems.name)}<br><b>${formatCount(tooltipItems.value)}</b><br>${tooltipItems.percent}%`,
      },
      legend: {
        type: "plain",
        orient: "vertical",
        left: 0,
        top: "middle",
        icon: "circle",
        itemWidth: 8,
        itemHeight: 8,
        itemGap: 8,
        textStyle: { color: colors.muted, fontSize: 10 },
      },
      title: {
        text: formatCount(total),
        subtext: "open tickets",
        left: "center",
        top: "36%",
        textStyle: { color: colors.text, fontSize: 24, fontWeight: 800 },
        subtextStyle: { color: colors.muted, fontSize: 11 },
      },
      series: [
        {
          type: "pie",
          radius: ["50%", "72%"],
          center: ["50%", "45%"],
          avoidLabelOverlap: true,
          itemStyle: { borderColor: colors.surface, borderWidth: 2, borderRadius: 4 },
          label: { show: false },
          labelLine: { show: false },
          emphasis: { scale: true, scaleSize: 4 },
          data: entries.map(([name, value]) => ({ name, value })),
          color: [
            colors.green,
            colors.blue,
            colors.amber,
            colors.slate,
            colors.purple,
            colors.coral,
          ],
        },
      ],
    },
    [
      {
        query: { maxWidth: 460 },
        option: {
          legend: {
            orient: "horizontal",
            left: "center",
            top: 0,
            itemGap: 5,
            textStyle: { color: colors.muted, fontSize: 9 },
          },
          title: { top: "48%" },
          series: [{ center: ["50%", "58%"], radius: ["44%", "64%"] }],
        },
      },
    ],
  )
}

function createOpenFlagsOption(colors, summary) {
  const flags = summary.open_flags || {}
  const hasPatch = flags.has_patch || 0
  const noPatch = flags.no_patch || 0
  const needsAttention = flags.needs_attention || 0
  const readyForReview = hasPatch - needsAttention
  return createResponsiveOption(
    {
      tooltip: {
        ...createTooltipBase(colors, "item"),
        formatter: (tooltipItems) => {
          if (tooltipItems.name === "Has patch") {
            return `${tooltipItems.marker}Has patch<br><b>${formatCount(hasPatch)}</b> open tickets<br>${tooltipItems.percent}%`
          }
          if (tooltipItems.name === "No patch") {
            return `${tooltipItems.marker}No patch<br><b>${formatCount(noPatch)}</b> open tickets<br>${tooltipItems.percent}%<br>Easy pickings: ${formatCount(flags.easy_pickings || 0)}`
          }
          if (tooltipItems.name === "Needs attention") {
            return `${tooltipItems.marker}Needs attention<br><b>${formatCount(needsAttention)}</b> open tickets<br>Needs better patch ${formatCount(flags.needs_better_patch || 0)}<br>Needs tests ${formatCount(flags.needs_tests || 0)}<br>Needs docs ${formatCount(flags.needs_docs || 0)}`
          }
          if (tooltipItems.name === "Ready for review") {
            return `${tooltipItems.marker}Ready for review<br><b>${formatCount(readyForReview)}</b> open tickets<br>Has patch and no requested changes`
          }
          return `${tooltipItems.marker}No patch<br><b>${formatCount(noPatch)}</b> open tickets`
        },
      },
      legend: {
        type: "plain",
        orient: "vertical",
        left: 0,
        top: "middle",
        icon: "circle",
        itemWidth: 8,
        itemHeight: 8,
        itemGap: 8,
        textStyle: { color: colors.muted, fontSize: 10 },
        data: ["No patch", "Has patch", "Needs attention", "Ready for review"],
      },
      title: {
        text: formatCount(summary.open),
        subtext: "open tickets",
        left: "center",
        top: "36%",
        textStyle: { color: colors.text, fontSize: 24, fontWeight: 800 },
        subtextStyle: { color: colors.muted, fontSize: 11 },
      },
      series: [
        {
          name: "Patch state",
          type: "pie",
          radius: ["32%", "50%"],
          center: ["50%", "45%"],
          avoidLabelOverlap: true,
          itemStyle: { borderColor: colors.surface, borderWidth: 2, borderRadius: 4 },
          label: { show: false },
          labelLine: { show: false },
          emphasis: { scale: true, scaleSize: 4 },
          data: [
            { name: "No patch", value: noPatch, itemStyle: { color: colors.slate } },
            { name: "Has patch", value: hasPatch, itemStyle: { color: colors.blue } },
          ],
        },
        {
          name: "Review state",
          type: "pie",
          radius: ["54%", "74%"],
          center: ["50%", "45%"],
          avoidLabelOverlap: true,
          itemStyle: { borderColor: colors.surface, borderWidth: 2, borderRadius: 4 },
          label: { show: false },
          labelLine: { show: false },
          emphasis: { scale: true, scaleSize: 4 },
          data: [
            {
              name: "No patch base",
              value: noPatch,
              itemStyle: { color: rgba(colors.slate, 0.22) },
            },
            { name: "Needs attention", value: needsAttention, itemStyle: { color: colors.coral } },
            { name: "Ready for review", value: readyForReview, itemStyle: { color: colors.green } },
          ],
        },
      ],
    },
    [
      {
        query: { maxWidth: 460 },
        option: {
          legend: {
            orient: "horizontal",
            left: "center",
            top: 0,
            itemGap: 5,
            textStyle: { color: colors.muted, fontSize: 9 },
          },
          title: { top: "48%" },
          series: [
            { center: ["50%", "58%"], radius: ["28%", "44%"] },
            { center: ["50%", "58%"], radius: ["48%", "66%"] },
          ],
        },
      },
    ],
  )
}

function createComponentsOption(colors, summary) {
  const rows = summary.open_top_components || []
  const topSum = rows.reduce((sum, row) => sum + row.count, 0)
  const otherCount = summary.open - topSum
  const palette = [
    colors.green,
    colors.blue,
    colors.amber,
    colors.purple,
    colors.cyan,
    colors.coral,
    colors.indigo,
    colors.slate,
  ]
  const isDark = globalThis.matchMedia("(prefers-color-scheme: dark)").matches
  const labelColor = isDark ? "#0b1a13" : "#ffffff"
  const data = rows.map((row, index) => ({
    name: row.component,
    value: row.count,
    itemStyle: { color: palette[index % palette.length] },
  }))
  if (otherCount > 0) {
    data.push({
      name: "Other components",
      value: otherCount,
      itemStyle: { color: colors.slate },
    })
  }
  const compactData = data.map((item) =>
    item.value < 55 && item.name.length > 4 ? { ...item, label: { show: false } } : item,
  )
  return createResponsiveOption(
    {
      tooltip: {
        ...createTooltipBase(colors, "item"),
        formatter: (tooltipItems) => {
          const share = formatPercent(tooltipItems.value / summary.open)
          return `<b>${escapeHtml(tooltipItems.name)}</b><br><b>${formatCount(tooltipItems.value)}</b> open tickets<br>${share}`
        },
      },
      series: [
        {
          type: "treemap",
          roam: false,
          nodeClick: false,
          breadcrumb: { show: false },
          left: 0,
          right: 0,
          top: 0,
          bottom: 0,
          itemStyle: { borderColor: colors.surface, borderWidth: 2, gapWidth: 2, borderRadius: 4 },
          label: {
            show: true,
            formatter: (tooltipItems) => `${tooltipItems.name}\n${formatCount(tooltipItems.value)}`,
            color: labelColor,
            fontSize: 11,
            fontWeight: 650,
            lineHeight: 14,
            overflow: "break",
          },
          upperLabel: { show: false },
          data,
        },
      ],
    },
    [
      {
        query: { maxWidth: 900 },
        option: {
          series: [{ label: { fontSize: 9, lineHeight: 11, padding: 1 } }],
        },
      },
      {
        query: { maxWidth: 520 },
        option: {
          series: [{ data: compactData, label: { fontSize: 8.5, lineHeight: 11, padding: 1 } }],
        },
      },
    ],
  )
}

function createTriageQueuesOption(colors, trac) {
  const queues = trac.summary.triage_queues || []
  const palette = {
    unreviewed: colors.amber,
    needs_patch: colors.blue,
    needs_review: colors.green,
    waiting_on_author: colors.coral,
    ready_for_checkin: colors.purple,
    design_decision_needed: colors.cyan,
    someday_maybe: colors.indigo,
  }
  const total = queues.reduce((sum, row) => sum + row.count, 0)
  const buckets = [
    {
      name: "Total open",
      value: total,
      color: colors.slate,
      total: true,
      description: "All open Trac tickets.",
    },
    ...queues.map((row) => ({
      name: row.queue,
      value: row.count,
      color: palette[row.key] || colors.slate,
      description: row.description,
    })),
  ]
  let running = total
  const base = []
  const values = []
  const bucketMetadata = []
  buckets.forEach((bucket) => {
    if (bucket.total) {
      base.push(0)
      values.push({
        value: bucket.value,
        itemStyle: { color: bucket.color },
      })
      bucketMetadata.push({ ...bucket, remaining: bucket.value })
    } else {
      running -= bucket.value
      base.push(running)
      values.push({
        value: bucket.value,
        itemStyle: { color: bucket.color },
      })
      bucketMetadata.push({ ...bucket, remaining: running })
    }
  })
  return createResponsiveOption(
    {
      animationDuration: 500,
      grid: { left: 10, right: 14, top: 30, bottom: 40, containLabel: true },
      tooltip: {
        ...createTooltipBase(colors, "axis"),
        formatter(tooltipItems) {
          const row = bucketMetadata[tooltipItems[0].dataIndex]
          const remaining = row.total ? "" : `<br>Remaining: <b>${formatCount(row.remaining)}</b>`
          return `<div style="font-weight:750;margin-bottom:4px">${escapeHtml(row.name)}</div><b>${formatCount(row.value)}</b> open tickets${remaining}<br>${escapeHtml(row.description)}`
        },
      },
      xAxis: {
        type: "category",
        data: buckets.map((bucket) => bucket.name),
        ...createAxisBase(colors),
        splitLine: { show: false },
        axisLabel: { color: colors.muted, fontSize: 10, interval: 0 },
      },
      yAxis: {
        type: "value",
        ...createAxisBase(colors),
        axisLabel: {
          color: colors.muted,
          fontSize: 11,
          formatter: (value) => formatCompactCount(value),
        },
      },
      series: [
        {
          name: "Base",
          type: "bar",
          stack: "waterfall",
          data: base,
          itemStyle: { color: "transparent" },
          emphasis: { disabled: true },
          tooltip: { show: false },
          silent: true,
        },
        {
          name: "Open tickets",
          type: "bar",
          stack: "waterfall",
          data: values,
          barMaxWidth: 46,
          label: {
            show: true,
            position: "top",
            color: colors.muted,
            fontSize: 11,
            formatter: (tooltipItems) =>
              tooltipItems.value ? formatCount(tooltipItems.value) : "",
          },
          emphasis: { focus: "series" },
        },
      ],
    },
    createWaterfallLabelMedia(),
  )
}

function createFundingHistoryOption(colors, filings) {
  const rows = (filings || [])
    .filter((row) => row?.year)
    .slice()
    .sort((a, b) => a.year - b.year)
  if (!rows.length) return createEmptyChartOption(colors, "No DSF filing history is available")
  return createResponsiveOption(
    {
      animationDuration: 500,
      grid: { left: 8, right: 14, top: 42, bottom: 50, containLabel: true },
      legend: {
        ...createLegendBase(colors),
        data: ["Total revenue", "Total functional expenses", "Year-end total assets"],
      },
      dataZoom: createZoomBase(colors, 0, { minValueSpan: 3 }),
      tooltip: {
        ...createTooltipBase(colors, "axis"),
        formatter(tooltipItems) {
          const row = rows[tooltipItems?.[0]?.dataIndex]
          if (!row) return ""
          const surplus = row.revenue - row.expenses
          return `<div style="font-weight:750;margin-bottom:4px">${row.year}<br>Form ${escapeHtml(row.form_type || "990")}</div>Total revenue: <b>${escapeHtml(formatCurrency(row.revenue))}</b><br>Total functional expenses: <b>${escapeHtml(formatCurrency(row.expenses))}</b><br>Surplus/(deficit): <b>${surplus > 0 ? "+" : surplus < 0 ? "-" : ""}${escapeHtml(formatCurrency(Math.abs(surplus)))}</b><br>Year-end total assets: <b>${escapeHtml(formatCurrency(row.assets))}</b>`
        },
      },
      xAxis: {
        type: "category",
        data: rows.map((row) => String(row.year)),
        boundaryGap: true,
        ...createAxisBase(colors),
        splitLine: { show: false },
        axisLabel: { color: colors.muted, fontSize: 10, interval: 0, hideOverlap: true },
      },
      yAxis: {
        type: "value",
        min: 0,
        ...createAxisBase(colors),
        axisLabel: {
          color: colors.muted,
          fontSize: 11,
          formatter: (value) => formatCompactCurrency(value),
        },
      },
      series: [
        {
          name: "Total revenue",
          type: "bar",
          barMaxWidth: 20,
          itemStyle: { color: colors.green },
          emphasis: { focus: "series" },
          data: rows.map((row) => row.revenue),
        },
        {
          name: "Total functional expenses",
          type: "bar",
          barMaxWidth: 20,
          itemStyle: { color: colors.coral },
          emphasis: { focus: "series" },
          data: rows.map((row) => row.expenses),
        },
        {
          name: "Year-end total assets",
          type: "line",
          symbol: "circle",
          symbolSize: 6,
          lineStyle: { width: 2.4, color: colors.blue },
          itemStyle: { color: colors.blue },
          emphasis: { focus: "series" },
          data: rows.map((row) => row.assets),
        },
      ],
    },
    [
      {
        query: { maxWidth: 560 },
        option: {
          grid: { left: 4, right: 8, bottom: 46 },
          xAxis: { axisLabel: { fontSize: 9, interval: 0 } },
        },
      },
    ],
  )
}

function createFundingRevenueOption(colors, report, filings) {
  if (!report) return createEmptyChartOption(colors, "No DSF 2024 budget data is available")
  const filing = (filings || []).find((row) => row.year === report.year) || (filings || []).at(-1)
  const total = report.budget || report.corporate + report.individual + report.other
  const contributions = report.corporate + report.individual
  const otherRevenue = report.other || 0
  const investmentIncome = Math.min(
    otherRevenue,
    Math.max(0, Number(filing?.investment_income) || 0),
  )
  const otherIncome = Math.max(0, Math.round((otherRevenue - investmentIncome) * 100) / 100)
  const groups = [
    {
      name: "Donations",
      value: contributions,
      itemStyle: { color: colors.green },
    },
  ]
  if (otherRevenue > 0) {
    groups.push({
      name: "Revenue",
      value: otherRevenue,
      itemStyle: { color: colors.slate },
    })
  }
  const leaves = [
    {
      name: "Corporate",
      value: report.corporate,
      group: "Donations",
      itemStyle: { color: colors.green },
    },
    {
      name: "Individual",
      value: report.individual,
      group: "Donations",
      itemStyle: { color: colors.blue },
    },
  ]
  if (otherRevenue > 0) {
    if (investmentIncome > 0) {
      leaves.push({
        name: "Investment income",
        value: investmentIncome,
        group: "Revenue",
        itemStyle: { color: colors.cyan },
      })
    }
    if (otherIncome > 0) {
      leaves.push({
        name: "Other income",
        value: otherIncome,
        group: "Revenue",
        itemStyle: { color: colors.slate },
      })
    }
  }
  const legend = createLegendBase(colors)
  delete legend.top
  return {
    animationDuration: 500,
    legend: {
      ...legend,
      type: "plain",
      bottom: 0,
      left: "center",
      right: "auto",
      data: leaves.map((row) => row.name),
      itemGap: 8,
      itemWidth: 8,
      itemHeight: 8,
      textStyle: { color: colors.muted, fontSize: 9 },
    },
    tooltip: {
      ...createTooltipBase(colors, "item"),
      formatter(item) {
        if (!item) return ""
        const share = total ? item.value / total : 0
        const group = item.data?.group
          ? `<br><span style="color:${colors.muted}">${escapeHtml(item.data.group)}</span>`
          : ""
        return `<b>${escapeHtml(item.name)}</b><br>${escapeHtml(formatCurrency(item.value))}<br>${escapeHtml(formatPercent(share))}${group}`
      },
    },
    series: [
      {
        name: "Revenue groups",
        type: "pie",
        radius: ["0%", "33%"],
        center: ["50%", "43%"],
        startAngle: 90,
        clockwise: true,
        sort: "none",
        selectedMode: false,
        label: {
          show: true,
          position: "inner",
          formatter: (item) => (item.percent >= 12 ? item.name : ""),
          color: colors.surface,
          fontSize: 8,
          fontWeight: 700,
        },
        labelLine: { show: false },
        itemStyle: { borderColor: colors.surface, borderWidth: 1 },
        emphasis: { scale: true, scaleSize: 3 },
        data: groups,
      },
      {
        name: "Revenue detail",
        type: "pie",
        radius: ["42%", "64%"],
        center: ["50%", "43%"],
        startAngle: 90,
        clockwise: true,
        sort: "none",
        selectedMode: false,
        label: { show: false },
        labelLine: { show: false },
        itemStyle: { borderColor: colors.surface, borderWidth: 2 },
        emphasis: { scale: true, scaleSize: 3 },
        data: leaves,
      },
    ],
  }
}

function createFundingSpendingOption(colors, report) {
  if (!report) return createEmptyChartOption(colors, "No DSF 2024 budget data is available")
  const data = [
    { name: "Wages", value: report.wages, itemStyle: { color: colors.amber } },
    { name: "Grants", value: report.grants, itemStyle: { color: colors.purple } },
    {
      name: "Fees and hosting",
      value: report.fees,
      itemStyle: { color: colors.cyan },
    },
    { name: "Surplus", value: report.surplus, itemStyle: { color: colors.coral } },
  ]
  const total = data.reduce((sum, row) => sum + (row.value || 0), 0)
  const legend = createLegendBase(colors)
  delete legend.top
  return {
    animationDuration: 500,
    legend: {
      ...legend,
      type: "plain",
      bottom: 0,
      left: "center",
      right: "auto",
      data: data.map((row) => row.name),
      itemGap: 8,
      itemWidth: 8,
      itemHeight: 8,
      textStyle: { color: colors.muted, fontSize: 9 },
    },
    tooltip: {
      ...createTooltipBase(colors, "item"),
      formatter(item) {
        if (!item) return ""
        const share = total ? item.value / total : 0
        return `<b>${escapeHtml(item.name)}</b><br>${escapeHtml(formatCurrency(item.value))}<br>${escapeHtml(formatPercent(share))}`
      },
    },
    series: [
      {
        name: "Spending",
        type: "pie",
        radius: ["42%", "64%"],
        center: ["50%", "43%"],
        startAngle: 90,
        clockwise: true,
        sort: "none",
        selectedMode: false,
        label: { show: false },
        labelLine: { show: false },
        itemStyle: { borderColor: colors.surface, borderWidth: 2 },
        emphasis: { scale: true, scaleSize: 3 },
        data,
      },
    ],
  }
}

function createFundingBalanceOption(colors, history) {
  const rows = history || []
  if (!rows.length) return createEmptyChartOption(colors, "No DSF balance history is available")
  return {
    animationDuration: 500,
    grid: { left: 8, right: 14, top: 16, bottom: 50, containLabel: true },
    dataZoom: createZoomBase(colors, 0, {
      minValueSpan: 30 * 24 * 60 * 60 * 1000,
    }),
    tooltip: {
      ...createTooltipBase(colors, "axis"),
      formatter(tooltipItems) {
        const item = tooltipItems?.[0]
        if (!item) return ""
        const [dateValue, balance] = Array.isArray(item.value)
          ? item.value
          : [item.name, item.value]
        const row = rows[item.dataIndex]
        const meetingLine = row?.meeting_date
          ? `<br><span style="color:${colors.muted}">Reported at the ${escapeHtml(formatIsoDate(row.meeting_date))} board meeting</span>`
          : ""
        return `<div style="font-weight:750;margin-bottom:4px">${escapeHtml(formatIsoDate(dateValue))}</div>${item.marker}Month-end balance <b>${escapeHtml(formatCurrency(balance))}</b>${meetingLine}`
      },
    },
    xAxis: {
      type: "time",
      ...createAxisBase(colors),
      axisLabel: {
        color: colors.muted,
        fontSize: 10,
        hideOverlap: true,
        formatter: (value) => {
          const date = new Date(value)
          return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`
        },
      },
      splitLine: { show: false },
    },
    yAxis: {
      type: "value",
      scale: true,
      ...createAxisBase(colors),
      axisLabel: {
        color: colors.muted,
        fontSize: 10,
        formatter: (value) => formatCompactCurrency(value),
      },
    },
    series: [
      {
        name: "Month-end balance",
        type: "line",
        data: rows.map((row) => [row.date, row.balance]),
        symbol: "none",
        lineStyle: { width: 2.4, color: colors.green },
        areaStyle: { color: rgba(colors.green, 0.1) },
        emphasis: { focus: "series" },
      },
    ],
  }
}

function createCriticalFundingOption(colors, critical) {
  const projects = critical?.projects || []
  if (!projects.length) {
    return createEmptyChartOption(colors, "No critical project data is available")
  }
  const maxContributors = Math.max(
    1,
    ...projects.map((project) => project.active_contributors || 0),
  )
  const maxSponsors = Math.max(
    0,
    ...projects.map((project) => project.github_sponsor_summary?.current_sponsors || 0),
  )
  const xAxisMin = critical?.minimum_monthly_downloads || 2_500_000
  const maxDownloads = Math.max(
    xAxisMin,
    ...projects.map((project) => project.monthly_downloads || 0),
  )
  const xAxisMax = 2 ** Math.ceil(Math.log2(maxDownloads))
  const yAxisMax = 2 ** Math.max(1, Math.ceil(Math.log2(maxSponsors + 1)))
  const points = projects.map((project) => {
    const sponsors = project.github_sponsor_summary || {}
    const total = sponsors.current_sponsors || 0
    const individual = sponsors.individual_sponsors || 0
    const organization = sponsors.organization_sponsors || 0
    const classified = individual + organization
    const organizationShare = total > 0 && classified > 0 ? (organization / classified) * 100 : 0
    return {
      name: project.label,
      value: [
        project.monthly_downloads || 0,
        total + 1,
        project.active_contributors || 0,
        organizationShare,
      ],
      project,
      itemStyle:
        total > 0 && classified > 0
          ? undefined
          : { color: rgba(colors.slate, 0.55), opacity: 0.55 },
    }
  })

  function symbolSize(value) {
    const contributors = value[2] || 0
    return 8 + Math.sqrt(contributors / maxContributors) * 36
  }

  return {
    animationDuration: 500,
    grid: { left: 44, right: 24, top: 48, bottom: 50, containLabel: true },
    tooltip: {
      ...createTooltipBase(colors, "item"),
      formatter: (tooltipItems) => {
        const project = tooltipItems.data.project
        const sponsors = project.github_sponsor_summary || {}
        const total = sponsors.current_sponsors || 0
        const accounts = (sponsors.accounts || []).map((account) => `@${account.handle}`).join(", ")
        const sponsorLine =
          total > 0
            ? `<br>GitHub sponsors: <b>${formatCount(total)}</b><br><span style="color:${colors.muted}">${formatCount(sponsors.individual_sponsors || 0)} individual<br>${formatCount(sponsors.organization_sponsors || 0)} organization${sponsors.anonymous_sponsors ? `<br>${formatCount(sponsors.anonymous_sponsors)} private` : ""}</span>`
            : "<br>GitHub sponsors: <b>0</b>"
        const accountLine = accounts
          ? `<br><span style="color:${colors.muted}">Sponsor accounts: ${escapeHtml(accounts)}</span>`
          : ""
        return `<div style="font-weight:750;margin-bottom:4px">${escapeHtml(project.label)}</div>
          Monthly downloads: <b>${formatSiCount(project.monthly_downloads || 0)}</b>
          ${sponsorLine}
          <br>Active contributors (last 90 days): <b>${formatCount(project.active_contributors || 0)}</b>
          ${accountLine}`
      },
    },
    visualMap: {
      type: "continuous",
      dimension: 3,
      min: 0,
      max: 100,
      orient: "horizontal",
      right: 8,
      top: 0,
      itemWidth: 10,
      itemHeight: 120,
      text: ["More org sponsors", "More individual sponsors"],
      textGap: 8,
      textStyle: { color: colors.muted, fontSize: 10 },
      inRange: { color: [colors.coral, colors.amber, colors.green] },
      calculable: false,
      hoverLink: false,
    },
    xAxis: {
      type: "log",
      logBase: 2,
      name: "Monthly PyPI downloads (log)",
      nameLocation: "middle",
      nameGap: 30,
      nameTextStyle: { color: colors.muted, fontSize: 11 },
      ...createAxisBase(colors),
      min: xAxisMin,
      max: xAxisMax,
      axisLabel: {
        color: colors.muted,
        fontSize: 10,
        formatter: (value) => formatSiCount(value),
      },
    },
    yAxis: {
      type: "log",
      logBase: 2,
      name: "Public GitHub sponsors (log)",
      nameLocation: "middle",
      nameRotate: 90,
      nameGap: 42,
      nameTextStyle: { color: colors.muted, fontSize: 11 },
      ...createAxisBase(colors),
      min: 1,
      max: yAxisMax,
      axisLabel: {
        color: colors.muted,
        fontSize: 10,
        formatter: (value) => formatCount(Math.max(0, Math.round(value - 1))),
      },
    },
    series: [
      {
        name: "Critical projects",
        type: "scatter",
        data: points,
        symbolSize,
        itemStyle: { opacity: 0.82 },
        emphasis: {
          focus: "series",
          itemStyle: { opacity: 1, borderColor: colors.text, borderWidth: 1 },
        },
      },
    ],
  }
}

function formatReleaseLocation(label) {
  return label === "main" ? "on main" : `in ${escapeHtml(label)}`
}

function createCodeHalfLifeOption(colors, data) {
  const labels = data?.labels || data?.versions || []
  const shippedKloc = data?.shipped_kloc || []
  if (!labels.length) {
    return createEmptyChartOption(colors, "No code half-life data")
  }

  const cells = []
  for (let cohortIndex = 0; cohortIndex < labels.length; cohortIndex += 1) {
    const row = data.survival_kloc?.[cohortIndex] || []
    const totalKloc = shippedKloc[cohortIndex]
    for (let releaseIndex = 0; releaseIndex < row.length; releaseIndex += 1) {
      const survivingKloc = row[releaseIndex]
      if (survivingKloc == null || !totalKloc) continue
      const sharePercent = Math.min(100, Math.max(0, (survivingKloc / totalKloc) * 100))
      const lineCount = Math.round(survivingKloc * 1000)
      cells.push([releaseIndex, cohortIndex, Number(sharePercent.toFixed(1)), lineCount])
    }
  }

  const heatColors = ["#f87171", "#fbbf24", "#34d399", "#22d3ee", "#60a5fa"]
  const labelColor = "#08120d"
  const baseOption = {
    animationDuration: 500,
    grid: { left: 12, right: 20, top: 18, bottom: 44, containLabel: true },
    tooltip: {
      ...createTooltipBase(colors, "item"),
      formatter: (tooltipItems) => {
        const [releaseIndex, cohortIndex, sharePercent, lineCount] = tooltipItems.value || []
        const cohort = labels[cohortIndex]
        const release = labels[releaseIndex]
        const totalKloc = shippedKloc[cohortIndex]
        const rowStyle =
          "display:flex;align-items:baseline;justify-content:space-between;gap:28px;min-width:240px;line-height:1.6"
        const labelStyle = `color:${colors.muted}`
        return `<div style="font-weight:750;margin-bottom:4px">Django ${escapeHtml(cohort)} → ${escapeHtml(release)}</div><div style="${rowStyle}"><span style="${labelStyle}">Newly added lines ${formatReleaseLocation(cohort)}</span><b>${formatSiCount(Math.round(totalKloc * 1000))} lines</b></div><div style="${rowStyle}"><span style="${labelStyle}">Still present ${formatReleaseLocation(release)}</span><b>${formatSiCount(lineCount)} lines</b></div><div style="${rowStyle}"><span style="${labelStyle}">Share that remains</span><b>${formatLocalizedValue(sharePercent, { maximumFractionDigits: 0 })}%</b></div>`
      },
    },
    xAxis: {
      type: "category",
      data: labels,
      name: "Later release or main",
      nameLocation: "middle",
      nameGap: 40,
      nameTextStyle: { color: colors.muted, fontSize: 11 },
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: {
        color: colors.muted,
        fontSize: 10,
        interval: 0,
        rotate: 45,
      },
    },
    yAxis: {
      type: "category",
      data: labels,
      inverse: true,
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: {
        color: colors.muted,
        fontSize: 10,
        interval: 0,
      },
    },
    visualMap: {
      show: false,
      min: 0,
      max: 100,
      dimension: 2,
      inRange: { color: heatColors },
    },
    series: [
      {
        name: "Share that remains",
        type: "heatmap",
        data: cells,
        label: {
          show: true,
          color: labelColor,
          fontSize: 9,
          fontWeight: 700,
          formatter: (tooltipItems) => formatSiCount(tooltipItems.value[3]),
        },
        itemStyle: { borderWidth: 0 },
        emphasis: {
          itemStyle: { shadowBlur: 8, shadowColor: "rgba(0, 0, 0, 0.3)" },
        },
      },
    ],
  }
  return createResponsiveOption(baseOption, [
    {
      query: { maxWidth: 760 },
      option: {
        series: [{ label: { show: false } }],
        xAxis: {
          nameGap: 32,
          axisLabel: { interval: 2, rotate: 45, fontSize: 9 },
        },
        yAxis: {
          axisLabel: { fontSize: 9 },
        },
      },
    },
  ])
}

function createContributorCountDelta(currentCount, previousCount, previousVersion) {
  if (!previousVersion) return ""
  const delta = currentCount - previousCount
  const className = delta > 0 ? "delta-good" : delta < 0 ? "delta-bad" : "delta-flat"
  return ` <sub class="stat-delta ${className}" title="Compared with ${escapeHtml(previousVersion)} (${formatCount(previousCount)})">${delta > 0 ? "+" : delta < 0 ? "-" : ""}${formatCount(Math.abs(delta))}</sub>`
}

function createContributorTenureOption(colors, data) {
  const labels = data?.labels || data?.versions || []
  const releaseContributorCounts = data?.release_contributor_counts || []
  if (!labels.length) {
    return createEmptyChartOption(colors, "No contributor tenure data")
  }

  const cells = []
  for (let releaseIndex = 0; releaseIndex < labels.length; releaseIndex += 1) {
    const row = data.continuing_contributor_counts?.[releaseIndex] || []
    const releaseContributorCount = releaseContributorCounts[releaseIndex]
    for (let laterReleaseIndex = 0; laterReleaseIndex < row.length; laterReleaseIndex += 1) {
      const continuingContributorCount = row[laterReleaseIndex]
      if (continuingContributorCount == null || !releaseContributorCount) continue
      const sharePercent = Math.min(
        100,
        Math.max(0, (continuingContributorCount / releaseContributorCount) * 100),
      )
      cells.push([
        laterReleaseIndex,
        releaseIndex,
        Number(sharePercent.toFixed(1)),
        continuingContributorCount,
      ])
    }
  }

  const heatColors = ["#f87171", "#fbbf24", "#34d399", "#22d3ee", "#60a5fa"]
  const labelColor = "#08120d"
  const baseOption = {
    animationDuration: 500,
    grid: { left: 12, right: 20, top: 18, bottom: 44, containLabel: true },
    tooltip: {
      ...createTooltipBase(colors, "item"),
      formatter: (tooltipItems) => {
        const [laterReleaseIndex, releaseIndex, sharePercent, continuingContributorCount] =
          tooltipItems.value || []
        const release = labels[releaseIndex]
        const laterRelease = labels[laterReleaseIndex]
        const releaseContributorCount = releaseContributorCounts[releaseIndex]
        const rowStyle =
          "display:flex;align-items:baseline;justify-content:space-between;gap:28px;min-width:240px;line-height:1.6"
        const labelStyle = `color:${colors.muted}`
        return `<div style="font-weight:750;margin-bottom:4px">Django ${escapeHtml(release)} → ${escapeHtml(laterRelease)}</div><div style="${rowStyle}"><span style="${labelStyle}">Contributors ${formatReleaseLocation(release)}</span><b>${formatCount(releaseContributorCount)}</b></div><div style="${rowStyle}"><span style="${labelStyle}">Also contributed ${formatReleaseLocation(laterRelease)}</span><b>${formatCount(continuingContributorCount)}</b></div><div style="${rowStyle}"><span style="${labelStyle}">Share of contributors</span><b>${formatLocalizedValue(sharePercent, { maximumFractionDigits: 0 })}%</b></div>`
      },
    },
    xAxis: {
      type: "category",
      data: labels,
      name: "Later release or main",
      nameLocation: "middle",
      nameGap: 40,
      nameTextStyle: { color: colors.muted, fontSize: 11 },
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: {
        color: colors.muted,
        fontSize: 10,
        interval: 0,
        rotate: 45,
      },
    },
    yAxis: {
      type: "category",
      data: labels,
      inverse: true,
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: {
        color: colors.muted,
        fontSize: 10,
        interval: 0,
      },
    },
    visualMap: {
      show: false,
      min: 0,
      max: 100,
      dimension: 2,
      inRange: { color: heatColors },
    },
    series: [
      {
        name: "Share of contributors",
        type: "heatmap",
        data: cells,
        label: {
          show: true,
          color: labelColor,
          fontSize: 9,
          fontWeight: 700,
          formatter: (tooltipItems) => formatSiCount(tooltipItems.value[3]),
        },
        itemStyle: { borderWidth: 0 },
        emphasis: {
          itemStyle: { shadowBlur: 8, shadowColor: "rgba(0, 0, 0, 0.3)" },
        },
      },
    ],
  }
  return createResponsiveOption(baseOption, [
    {
      query: { maxWidth: 760 },
      option: {
        series: [{ label: { show: false } }],
        xAxis: {
          nameGap: 32,
          axisLabel: { interval: 2, rotate: 45, fontSize: 9 },
        },
        yAxis: {
          axisLabel: { fontSize: 9 },
        },
      },
    },
  ])
}

function createTicketAgeScatterOption(colors, scatter) {
  const points = (scatter?.points || []).map((point) => [
    point.ticket_age_days,
    point.lines_of_code,
    point.changed_files,
    point,
  ])

  function formatDays(days) {
    return days < 1
      ? `${formatLocalizedValue(Math.max(1, Math.round(days * 24)))}h`
      : `${formatLocalizedValue(Math.round(days * 10) / 10)}d`
  }

  return {
    animationDuration: 500,
    grid: { left: 12, right: 32, top: 28, bottom: 48, containLabel: true },
    tooltip: {
      ...createTooltipBase(colors, "item"),
      formatter: (tooltipItems) => {
        const point = tooltipItems.data[3]
        return `<b>Ticket #${point.ticket_id}</b><br>PR #${point.pull_request}<br>${escapeHtml(point.author)}<br>Ticket age: ${formatDays(point.ticket_age_days)}<br>Lines of code: ${formatCount(point.lines_of_code)}<br>Files changed: ${formatCount(point.changed_files)}`
      },
    },
    xAxis: {
      type: "log",
      logBase: 10,
      name: "Ticket age since creation (log days)",
      nameLocation: "middle",
      nameGap: 30,
      nameTextStyle: { color: colors.muted, fontSize: 11 },
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: {
        color: colors.muted,
        fontSize: 10,
        formatter: (value) =>
          value >= 1
            ? `${formatLocalizedValue(value, { maximumFractionDigits: 1 })}d`
            : `${formatLocalizedValue(Math.max(1, Math.round(value * 24)))}h`,
      },
    },
    yAxis: {
      type: "log",
      logBase: 10,
      name: "Lines of code",
      nameLocation: "end",
      nameGap: 12,
      nameTextStyle: { color: colors.muted, fontSize: 11 },
      ...createAxisBase(colors),
      axisLabel: {
        color: colors.muted,
        fontSize: 10,
        formatter: (value) => formatCompactCount(value),
      },
    },
    series: [
      {
        name: "Merged pull requests",
        type: "scatter",
        data: points,
        symbolSize: 9,
        itemStyle: { color: colors.blue, opacity: 0.65 },
        emphasis: { focus: "series" },
      },
    ],
  }
}

function getFeatureLabelColors(colors) {
  return {
    "Django Core": colors.green,
    "Third Party Package": colors.blue,
    "Needs team": colors.amber,
    "Needs requirements": colors.coral,
    "Models/ORM": colors.purple,
    Admin: colors.cyan,
    "Frontend/JavaScript": colors.indigo,
    Views: colors.slate,
    Documentation: colors.amber,
    Templates: colors.coral,
  }
}

function createFeatureLabelsOption(colors, repository, releases) {
  const monthly = repository.label_monthly || { dates: [], series: [] }
  const palette = getFeatureLabelColors(colors)
  return {
    animationDuration: 500,
    grid: { left: 8, right: 14, top: 36, bottom: 16, containLabel: true },
    legend: createLegendBase(colors),
    tooltip: {
      ...createTooltipBase(colors, "axis"),
      formatter(tooltipItems) {
        if (!tooltipItems || !tooltipItems.length) return ""
        const rows = tooltipItems
          .filter((item) => item.value)
          .map(
            (item) =>
              `<div style="display:flex;align-items:center;justify-content:space-between;gap:18px;min-width:160px"><span>${item.marker}${escapeHtml(item.seriesName)}</span><b>${formatCount(item.value)}</b></div>`,
          )
          .join("")
        return `<div style="font-weight:750;margin-bottom:6px">${escapeHtml(tooltipItems[0].axisValue)}</div>${rows}`
      },
    },
    xAxis: {
      type: "category",
      data: monthly.dates,
      boundaryGap: true,
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: { color: colors.muted, fontSize: 10, hideOverlap: true },
    },
    yAxis: {
      type: "value",
      ...createAxisBase(colors),
      axisLabel: {
        color: colors.muted,
        fontSize: 10,
        formatter: (value) => formatCompactCount(value),
      },
    },
    series: addTimelineMarkers(
      monthly.series.map((row) => ({
        name: row.name,
        type: "bar",
        stack: "labels",
        data: row.data,
        barMaxWidth: 18,
        itemStyle: { color: palette[row.name] || colors.slate },
        emphasis: { focus: "series" },
      })),
      colors,
      releases,
      monthly.dates,
    ),
  }
}

function createCalendarSeries(data) {
  const github = data.github.org.daily
  const trac = data.trac.daily
  const tracMap = new Map(
    trac.dates.map((day, index) => [day, (trac.opened[index] || 0) + (trac.closed[index] || 0)]),
  )
  return github.dates.map((day, index) => {
    const githubCount = (github.opened[index] || 0) + (github.closed[index] || 0)
    const tracCount = tracMap.get(day) || 0
    return [day, githubCount + tracCount]
  })
}

function createCalendarOption(colors, data, dimensions) {
  const points = createCalendarSeries(data)
  const counts = points.map((point) => point[1])
  const positive = counts.filter((value) => value > 0).sort((a, b) => a - b)

  function quantile(fraction) {
    return positive.length
      ? positive[Math.min(positive.length - 1, Math.floor((positive.length - 1) * fraction))]
      : 1
  }

  const t1 = Math.max(1, quantile(0.25))
  const t2 = Math.max(t1, quantile(0.5))
  const t3 = Math.max(t2, quantile(0.75))
  const pieces = [
    { value: 0, color: colors.cal0 },
    { min: 1, max: t1, color: colors.cal1 },
  ]
  if (t2 > t1) pieces.push({ min: t1 + 1, max: t2, color: colors.cal2 })
  if (t3 > t2) pieces.push({ min: t2 + 1, max: t3, color: colors.cal3 })
  // ECharts treats `min` without `max` as exclusive, so use `gte` for the inclusive top range.
  pieces.push({ gte: t3 + 1, color: colors.cal4 })
  const container = document.getElementById("chart-calendar")
  const width = dimensions?.width || container?.clientWidth || 860

  function parseDate(value) {
    const [year, month, day] = value.split("-").map(Number)
    return new Date(year, month - 1, day)
  }

  const rangeStart = parseDate(points[0][0])
  const rangeEnd = parseDate(points[points.length - 1][0])
  const allDays = Math.round((rangeEnd - rangeStart) / 86_400_000) + 1
  const weeks = Math.floor((allDays + rangeStart.getDay() + 6) / 7)
  const labelSpace = 32
  const cellSize = Math.max(5, Math.floor((width - labelSpace - 16) / weeks))
  const chartTop = dimensions?.height
    ? Math.max(24, Math.round((dimensions.height - cellSize * 7) / 2))
    : 24
  const chartBottom = 6
  if (!dimensions?.height && container) {
    container.style.height = `${chartTop + cellSize * 7 + chartBottom}px`
  }
  const contentWidth = labelSpace + cellSize * weeks
  const calendarLeft = Math.round((width - contentWidth) / 2) + labelSpace
  const monthNames =
    width < 560 ? ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"] : "en"
  return {
    animationDuration: 500,
    tooltip: {
      ...createTooltipBase(colors, "item"),
      formatter: (tooltipItems) => {
        const point = tooltipItems.value || []
        return `<b>${escapeHtml(point[0])}</b><br><b>${formatCount(point[1])}</b> contribution events`
      },
    },
    visualMap: {
      show: false,
      type: "piecewise",
      pieces,
    },
    calendar: {
      range: [points[0][0], points[points.length - 1][0]],
      left: calendarLeft,
      top: chartTop,
      cellSize: [cellSize, cellSize],
      orient: "horizontal",
      splitLine: { show: false },
      itemStyle: { color: "transparent", borderWidth: 0 },
      dayLabel: {
        firstDay: 0,
        margin: 8,
        color: colors.muted,
        fontSize: 10,
        nameMap: ["", "Mon", "", "Wed", "", "Fri", ""],
      },
      monthLabel: {
        nameMap: monthNames,
        margin: 8,
        color: colors.muted,
        fontSize: 10,
      },
      yearLabel: { show: false },
    },
    series: [
      {
        type: "heatmap",
        coordinateSystem: "calendar",
        data: points,
        itemStyle: {
          borderColor: colors.surface,
          borderWidth: 2,
          borderRadius: 3,
        },
        emphasis: { itemStyle: { borderColor: colors.text } },
      },
    ],
  }
}

function createPipelineWaterfallOption(colors, data) {
  const deps = data.proposals.repositories["django/deps"]
  const board = data.proposals.repositories["django/new-features"].board

  function statusCount(name) {
    const found = (board.statuses || []).find((item) => item.name === name)
    return found ? found.count : 0
  }

  function stageCount(name) {
    const found = (deps.stages || []).find((item) => item.stage === name)
    return found ? found.count : 0
  }

  const depTotal = (deps.stages || []).reduce((sum, item) => sum + item.count, 0)
  const total = board.total + depTotal
  const buckets = [
    { name: "Total tracked", value: total, color: colors.slate, total: true },
    { name: "Idea", value: statusCount("Idea"), color: colors.blue },
    {
      name: "Refinement / DEP draft",
      value: statusCount("Idea refinement - Team creation - For approval") + stageCount("draft"),
      color: colors.cyan,
    },
    {
      name: "In progress / DEP accepted",
      value: statusCount("In progress") + stageCount("accepted"),
      color: colors.amber,
    },
    {
      name: "Working solution",
      value: statusCount("Working solution - Review - Feedback"),
      color: colors.purple,
    },
    {
      name: "Needs maintainer",
      value: statusCount("Needs maintainer (Django only)"),
      color: colors.coral,
    },
    {
      name: "Done / DEP final",
      value: statusCount("Done") + stageCount("final"),
      color: colors.green,
    },
    {
      name: "Other closed",
      value: stageCount("rejected") + stageCount("superseded") + stageCount("withdrawn"),
      color: colors.coral,
    },
  ]
  let running = total
  const base = []
  const values = []
  const bucketMetadata = []
  buckets.forEach((bucket) => {
    if (bucket.total) {
      base.push(0)
      values.push({
        value: bucket.value,
        itemStyle: { color: bucket.color },
      })
      bucketMetadata.push({ ...bucket, remaining: bucket.value })
    } else {
      running -= bucket.value
      base.push(running)
      values.push({
        value: bucket.value,
        itemStyle: { color: bucket.color },
      })
      bucketMetadata.push({ ...bucket, remaining: running })
    }
  })
  return createResponsiveOption(
    {
      animationDuration: 500,
      grid: { left: 10, right: 14, top: 30, bottom: 40, containLabel: true },
      tooltip: {
        ...createTooltipBase(colors, "axis"),
        formatter(tooltipItems) {
          const row = bucketMetadata[tooltipItems[0].dataIndex]
          const remaining = row.total
            ? ""
            : `<br>Remaining items: <b>${formatCount(row.remaining)}</b>`
          return `<div style="font-weight:750;margin-bottom:4px">${escapeHtml(row.name)}</div><b>${formatCount(row.value)}</b> items${remaining}`
        },
      },
      xAxis: {
        type: "category",
        data: buckets.map((bucket) => bucket.name),
        ...createAxisBase(colors),
        splitLine: { show: false },
        axisLabel: { color: colors.muted, fontSize: 10, interval: 0 },
      },
      yAxis: {
        type: "value",
        ...createAxisBase(colors),
        axisLabel: {
          color: colors.muted,
          fontSize: 11,
          formatter: (value) => formatCompactCount(value),
        },
      },
      series: [
        {
          name: "Base",
          type: "bar",
          stack: "waterfall",
          data: base,
          itemStyle: { color: "transparent" },
          emphasis: { disabled: true },
          tooltip: { show: false },
          silent: true,
        },
        {
          name: "Items",
          type: "bar",
          stack: "waterfall",
          data: values,
          barMaxWidth: 46,
          label: {
            show: true,
            position: "top",
            color: colors.muted,
            fontSize: 11,
            formatter: (tooltipItems) =>
              tooltipItems.value ? formatCount(tooltipItems.value) : "",
          },
          emphasis: { focus: "series" },
        },
      ],
    },
    createWaterfallLabelMedia(),
  )
}

function createNewFeatureOption(colors, trac, releases) {
  const monthly = trac.monthly || { dates: [] }
  const dates = monthly.dates || []
  return {
    animationDuration: 500,
    grid: { left: 8, right: 14, top: 36, bottom: 46, containLabel: true },
    legend: createLegendBase(colors),
    tooltip: {
      ...createTooltipBase(colors, "axis"),
      formatter: formatAxisTooltip,
    },
    xAxis: {
      type: "category",
      data: dates,
      boundaryGap: true,
      ...createAxisBase(colors),
      splitLine: { show: false },
      axisLabel: { color: colors.muted, fontSize: 11, hideOverlap: true },
    },
    yAxis: [
      {
        type: "value",
        min: 0,
        ...createAxisBase(colors),
        axisLabel: {
          color: colors.muted,
          fontSize: 11,
          formatter: (value) => formatCompactCount(value),
        },
      },
      {
        type: "value",
        position: "right",
        min: 0,
        ...createAxisBase(colors),
        splitLine: { show: false },
        axisLabel: {
          color: colors.muted,
          fontSize: 11,
          formatter: (value) => formatCompactCount(value),
        },
      },
    ],
    dataZoom: createZoomBase(colors, calculateDefaultZoomStart(dates, 12)),
    series: addTimelineMarkers(
      [
        {
          name: "Opened",
          type: "bar",
          data: monthly.new_feature_opened || [],
          barMaxWidth: 12,
          itemStyle: { color: colors.green },
          emphasis: { focus: "series" },
        },
        {
          name: "Closed",
          type: "bar",
          data: monthly.new_feature_closed || [],
          barMaxWidth: 12,
          itemStyle: { color: colors.coral },
          emphasis: { focus: "series" },
        },
        {
          name: "Open new feature tickets",
          type: "line",
          yAxisIndex: 1,
          data: monthly.new_feature_open_total || [],
          smooth: true,
          symbol: "none",
          lineStyle: { width: 2.4, color: colors.slate },
          itemStyle: { color: colors.slate },
          areaStyle: { color: rgba(colors.slate, 0.07) },
        },
      ],
      colors,
      releases,
      dates,
    ),
  }
}

function renderSummary(data) {
  const metadata = data.meta
  const tracSummary = data.trac.summary
  const djangoSummary = data.github.django.summary
  const orgSummary = data.github.org.summary
  const ai = data.github.django.ai
  const deps = data.proposals.repositories["django/deps"]
  const newFeatures = data.proposals.repositories["django/new-features"]
  const board = newFeatures.board

  const generatedLabel = formatUtcDateTime(metadata.generated_at)
  document.getElementById("freshness-text").innerHTML =
    `<span class="freshness-prefix">Updated </span>${escapeHtml(generatedLabel)}`
  document.getElementById("freshness").title =
    `Data updated ${generatedLabel}. Refreshes every hour at minute 0 UTC.`
  document.getElementById("components-description").textContent =
    "Current open Trac tickets by component."
  document.getElementById("open-type-description").textContent =
    "Current open Trac tickets by type."
  document.getElementById("open-flags-description").textContent =
    "Current open Trac tickets by patch and review state in nested rings."
  document.getElementById("triage-queues-description").textContent =
    "Current open Trac tickets by triage queue."
  document.getElementById("scatter-description").textContent =
    "The chart matches fixed Trac tickets to main-branch django/django pull requests merged in the last 2 years. Each ticket appears once. Both axes use a log scale."
  const codeHalfLife = data.code_half_life
  if (codeHalfLife && document.getElementById("code-half-life-stats")) {
    const versions = codeHalfLife.versions || []
    const summary = codeHalfLife.summary || {}
    const latestVersion = versions.at(-1) || ""
    const latestShippedKloc =
      versions.length > 0 ? (codeHalfLife.shipped_kloc || [])[versions.length - 1] || 0 : 0
    document.getElementById("code-half-life-description").textContent =
      `Each row is a Django feature release or main. The chart tracks lines added to Python files under django/ in django/django for that release. It shows how many of those lines remain in each later release or main. The diagonal is 100%. Colors show the share that remains. The tooltip shows cell details.`
    document.getElementById("code-half-life-stats").innerHTML = `
      <div class="mini-stat">
        <span class="mini-label">Pooled half-life</span>
        <span class="mini-value">${summary.half_life_releases == null ? "n/a" : `${formatLocalizedValue(summary.half_life_releases, { maximumFractionDigits: 1 })} releases`}</span>
        <span class="mini-sub">Share falls below 50%</span>
      </div>
      <div class="mini-stat">
        <span class="mini-label">Shipped in ${escapeHtml(latestVersion)}</span>
        <span class="mini-value">${formatLocalizedValue(latestShippedKloc, { maximumFractionDigits: 1 })} kLOC</span>
        <span class="mini-sub">Formatting revisions excluded</span>
      </div>
      <div class="mini-stat">
        <span class="mini-label">Current code</span>
        <span class="mini-value">${formatLocalizedValue(summary.current_kloc || 0, { maximumFractionDigits: 1 })} kLOC</span>
        <span class="mini-sub">Python files under django/</span>
      </div>
    `
  }
  const funding = data.funding
  if (funding && document.getElementById("funding-tiles")) {
    const dsf = funding.dsf || {}
    const fundraising = dsf.fundraising || {}
    const balanceHistory = dsf.balance_history || []
    const latestBalance = dsf.latest_balance
    const sponsors = funding.github_sponsor_account || {}
    const critical = funding.critical_projects || {}
    const criticalSummary = critical.summary || {}
    const previousBalance = balanceHistory.length > 1 ? balanceHistory.at(-2) : null
    const balanceChange =
      latestBalance && previousBalance ? latestBalance.balance - previousBalance.balance : null
    const balanceChangeShare =
      balanceChange != null && previousBalance.balance
        ? balanceChange / previousBalance.balance
        : null
    const balanceChangeSign =
      balanceChange == null || balanceChange === 0 ? "" : balanceChange > 0 ? "+" : "-"
    const balanceDeltaTitle =
      previousBalance && latestBalance && balanceChange != null
        ? `${balanceChangeSign}${formatCurrency(Math.abs(balanceChange))} (${balanceChangeSign}${formatPercent(Math.abs(balanceChangeShare || 0))}) compared with the previous month, from ${formatIsoDate(previousBalance.date)} to ${formatIsoDate(latestBalance.date)}`
        : ""
    const balanceDeltaHtml =
      balanceChange == null
        ? ""
        : `<sub class="stat-delta delta-${balanceChange >= 0 ? "good" : "bad"}" title="${escapeHtml(balanceDeltaTitle)}">${balanceChangeSign}${escapeHtml(formatCurrency(Math.abs(balanceChange)))}</sub>`
    const balanceChangeSub =
      previousBalance && latestBalance && balanceChange != null
        ? `${balanceChangeSign}${escapeHtml(formatPercent(Math.abs(balanceChangeShare || 0)))} compared with the previous month`
        : ""
    const remainingAmount = Number(fundraising.remaining_amount)
    const daysRemaining = Number(fundraising.days_remaining)
    const goalReached = Number.isFinite(remainingAmount) && remainingAmount <= 0
    const daysRemainingLabel = Number.isFinite(daysRemaining)
      ? ` with ${formatCount(daysRemaining)} ${daysRemaining === 1 ? "day" : "days"} left`
      : ""
    const remainingLabel = !Number.isFinite(remainingAmount)
      ? "Remaining amount not available"
      : goalReached
        ? "Goal reached"
        : `${formatCurrency(remainingAmount)} to go${daysRemainingLabel}`
    const goalYear = Number(fundraising.goal_year)
    const fundraisingHistory = dsf.fundraising_history || []
    const previousFundraising = fundraisingHistory.find((row) => row.year === goalYear - 1)
    const currentRaised = Number(fundraising.donated_amount)
    const previousRaised = Number(previousFundraising?.raised)
    const fundraisingChange =
      Number.isFinite(currentRaised) && Number.isFinite(previousRaised)
        ? currentRaised - previousRaised
        : null
    const fundraisingChangeShare =
      fundraisingChange != null && previousRaised ? fundraisingChange / previousRaised : null
    const fundraisingChangeSign =
      fundraisingChange == null || fundraisingChange === 0 ? "" : fundraisingChange > 0 ? "+" : "-"
    const fundraisingDeltaTitle =
      previousFundraising && fundraisingChange != null
        ? `${fundraisingChangeSign}${formatCurrency(Math.abs(fundraisingChange))} (${fundraisingChangeSign}${formatPercent(Math.abs(fundraisingChangeShare || 0))}) compared with ${formatCurrency(previousRaised)} raised in ${previousFundraising.year}`
        : ""
    const fundraisingDeltaHtml =
      fundraisingChange == null
        ? ""
        : `<sub class="stat-delta delta-${fundraisingChange >= 0 ? "good" : "bad"}" title="${escapeHtml(fundraisingDeltaTitle)}">${fundraisingChangeSign}${escapeHtml(formatCurrency(Math.abs(fundraisingChange)))}</sub>`
    const sponsorCount =
      sponsors.current_sponsors == null ? "n/a" : formatCount(sponsors.current_sponsors)
    const tiles = [
      {
        accent: "purple",
        href: "#funding-balance",
        label: "DSF balance",
        value: latestBalance ? escapeHtml(formatCurrency(latestBalance.balance)) : "n/a",
        valueHtml: latestBalance
          ? `${escapeHtml(formatCurrency(latestBalance.balance))}${balanceDeltaHtml}`
          : "n/a",
        sub: latestBalance
          ? `As of ${escapeHtml(formatIsoDate(latestBalance.date))}<br>${balanceChangeSub ? `${balanceChangeSub}<br>` : ""}Board meeting minutes`
          : "No balance data",
      },
      {
        accent: goalReached ? "green" : "amber",
        href: "#funding-history",
        label: `DSF ${fundraising.goal_year || ""} raised`.trim(),
        value: Number.isFinite(currentRaised) ? escapeHtml(formatCurrency(currentRaised)) : "n/a",
        valueHtml: Number.isFinite(currentRaised)
          ? `${escapeHtml(formatCurrency(currentRaised))}${fundraisingDeltaHtml}`
          : "n/a",
        sub: `${formatCount(fundraising.progress_percent)}% of ${escapeHtml(formatCurrency(fundraising.goal_amount))} goal<br>${escapeHtml(remainingLabel)}${previousFundraising ? `<br>${previousFundraising.year} raised ${escapeHtml(formatCurrency(previousRaised))}` : ""}`,
      },
      {
        accent: "cyan",
        label: "GitHub Sponsors",
        value: sponsors.goal_percent == null ? "n/a" : `${formatCount(sponsors.goal_percent)}%`,
        sub:
          sponsors.monthly_goal == null
            ? "No goal data"
            : `of a ${escapeHtml(formatCurrency(sponsors.monthly_goal))} per month goal<br>${escapeHtml(sponsorCount)} current sponsors`,
      },
      {
        accent: "coral",
        href: "#critical-projects",
        label: "Critical project sponsors",
        value: formatCount(criticalSummary.github_sponsor_count),
        sub: `${formatCount(criticalSummary.projects_with_public_sponsors)} of ${formatCount(criticalSummary.critical_project_count)} projects<br>${formatCount(criticalSummary.github_individual_sponsor_count)} individual sponsors<br>${formatCount(criticalSummary.github_organization_sponsor_count)} organization sponsors`,
      },
    ]
    document.getElementById("funding-tiles").innerHTML = tiles
      .map((tile) => {
        const tag = tile.href ? "a" : "article"
        const href = tile.href ? ` href="${escapeHtml(tile.href)}"` : ""
        return `<${tag} class="stat-card accent-${tile.accent}"${href}>
          <div class="stat-label">${escapeHtml(tile.label)}</div>
          <div class="stat-value">${tile.valueHtml || tile.value}</div>
          <div class="stat-sub">${tile.sub}</div>
        </${tag}>`
      })
      .join("")
  }
  const fellowship = data.fellowship
  const fellowshipSection = document.getElementById("fellowship")
  if (fellowshipSection) fellowshipSection.hidden = !fellowship
  if (fellowship && document.getElementById("fellowship-tiles")) {
    const summary = fellowship.summary || {}
    const last90Days = summary.last_90d || {}
    const currentFellowNames = (fellowship.terms || [])
      .filter((fellow) => fellow.is_current)
      .map((fellow) => fellow.name || fellow.login)
    document.getElementById("fellowship-roster").textContent = currentFellowNames.length
      ? `Current Fellows: ${currentFellowNames.join(", ")}`
      : "No active Fellows"
    const tiles = [
      {
        accent: "amber",
        href: "#fellowship-workload",
        label: "Pull requests reviewed",
        value: formatCount(last90Days.pull_requests_reviewed),
        valueHtml: `${formatCount(last90Days.pull_requests_reviewed)}${createPreviousDelta(last90Days.pull_requests_reviewed, last90Days.pull_requests_reviewed_previous_90d)}`,
        sub: `${formatPercent(last90Days.pull_requests_reviewed_share)} of reviewed pull requests<br>last 90 days`,
      },
      {
        accent: "green",
        href: "#fellowship-workload",
        label: "Trac tickets triaged",
        value: formatCount(last90Days.trac_tickets_triaged),
        valueHtml: `${formatCount(last90Days.trac_tickets_triaged)}${createPreviousDelta(last90Days.trac_tickets_triaged, last90Days.trac_tickets_triaged_previous_90d)}`,
        sub: `New tickets accepted, deferred, or closed<br>last 90 days`,
      },
      {
        accent: "coral",
        href: "#fellowship-workload",
        label: "Security work",
        value: formatCount(last90Days.security_work),
        valueHtml: `${formatCount(last90Days.security_work)}${createPreviousDelta(last90Days.security_work, last90Days.security_work_previous_90d)}`,
        sub: `${formatCount(last90Days.cve_advisories)} CVE advisories<br>${formatCount(last90Days.not_security_tickets)} not-security tickets<br>last 90 days`,
      },
    ]
    document.getElementById("fellowship-tiles").innerHTML = tiles
      .map(
        (tile) => `<a class="stat-card accent-${tile.accent}" href="${escapeHtml(tile.href)}">
          <div class="stat-label">${escapeHtml(tile.label)}</div>
          <div class="stat-value">${tile.valueHtml || tile.value}</div>
          <div class="stat-sub">${tile.sub}</div>
        </a>`,
      )
      .join("")
  }
  const critical = funding?.critical_projects
  if (critical && document.getElementById("critical-funding-stats")) {
    const summary = critical.summary || {}
    document.getElementById("critical-funding-stats").innerHTML = `
      <div class="mini-stat">
        <span class="mini-label">Projects with sponsors</span>
        <span class="mini-value">${formatCount(summary.projects_with_public_sponsors)} / ${formatCount(summary.critical_project_count)}</span>
        <span class="mini-sub">Public GitHub sponsor accounts</span>
      </div>
      <div class="mini-stat">
        <span class="mini-label">Public GitHub sponsors</span>
        <span class="mini-value">${formatCount(summary.github_sponsor_count)}</span>
        <span class="mini-sub">${formatCount(summary.github_sponsor_account_count)} public sponsor accounts</span>
      </div>
      <div class="mini-stat">
        <span class="mini-label">Individual and organization sponsors</span>
        <span class="mini-value">${formatCount(summary.github_individual_sponsor_count)} / ${formatCount(summary.github_organization_sponsor_count)}</span>
        <span class="mini-sub">${formatCount(summary.github_anonymous_sponsor_count)} private sponsors</span>
      </div>
      <div class="mini-stat">
        <span class="mini-label">No public sponsors</span>
        <span class="mini-value">${formatCount(summary.projects_with_no_public_sponsors)}</span>
        <span class="mini-sub">Top projects without sponsor accounts</span>
      </div>
    `
  }
  const contributorTenure = data.contributor_tenure
  if (contributorTenure && document.getElementById("contributor-tenure-stats")) {
    const versions = contributorTenure.versions || []
    const summary = contributorTenure.summary || {}
    const latestVersion = versions.at(-1) || ""
    const previousVersion = versions.at(-2) || ""
    const contributorCounts = contributorTenure.release_contributor_counts || []
    const latestReleaseIndex = versions.length - 1
    const latestContributorCount =
      latestReleaseIndex >= 0 ? contributorCounts[latestReleaseIndex] || 0 : 0
    const previousContributorCount =
      latestReleaseIndex > 0 ? contributorCounts[latestReleaseIndex - 1] || 0 : 0
    document.getElementById("contributor-tenure-description").textContent =
      `Each row is a Django feature release or main. Each cell shows how many contributors from that row also contributed in a later release or main. The diagonal is 100%. Colors show the share that also contributed. The tooltip shows cell details.`
    document.getElementById("contributor-tenure-stats").innerHTML = `
      <div class="mini-stat">
        <span class="mini-label">Mean tenure</span>
        <span class="mini-value">${summary.mean_tenure_releases == null ? "n/a" : `${formatLocalizedValue(summary.mean_tenure_releases, { maximumFractionDigits: 1 })} releases`}</span>
        <span class="mini-sub">Excludes main-only contributors</span>
      </div>
      <div class="mini-stat">
        <span class="mini-label">Contributors in ${escapeHtml(latestVersion)}</span>
        <span class="mini-value">${formatCount(latestContributorCount)}${createContributorCountDelta(latestContributorCount, previousContributorCount, previousVersion)}</span>
        <span class="mini-sub">Unique commit authors</span>
      </div>
      <div class="mini-stat">
        <span class="mini-label">Total contributors</span>
        <span class="mini-value">${formatCount(summary.total_contributor_count || 0)}</span>
        <span class="mini-sub">Across all history</span>
      </div>
    `
  }
  const calendarPoints = createCalendarSeries(data)
  const calendarCounts = calendarPoints.map((point) => point[1])
  const calendarTotal = calendarCounts.reduce((sum, value) => sum + value, 0)
  const activeDays = calendarCounts.filter((value) => value > 0).length
  const busiest = calendarPoints.reduce(
    (best, point) => (point[1] > best[1] ? point : best),
    calendarPoints[0],
  )
  document.getElementById("calendar-description").textContent =
    "Counts GitHub issues and pull requests opened or closed each day. Also counts Trac tickets opened or closed each day. Covers the last 365 days."
  document.getElementById("calendar-stats").innerHTML = `
      <div class="mini-stat"><span class="mini-label">Contribution events</span><span class="mini-value">${formatCount(calendarTotal)}</span><span class="mini-sub">GitHub + Trac</span></div>
      <div class="mini-stat"><span class="mini-label">Active days</span><span class="mini-value">${formatCount(activeDays)}</span><span class="mini-sub">of 365 days</span></div>
      <div class="mini-stat"><span class="mini-label">Busiest day</span><span class="mini-value">${formatCount(busiest[1])}</span><span class="mini-sub">${escapeHtml(busiest[0])}</span></div>
    `
  const useRecentAi = ai.recent_90d.disclosed > 0
  const aiShare = useRecentAi ? ai.recent_90d.used_share : ai.summary.used_share
  const aiUsed = useRecentAi ? ai.recent_90d.used : ai.summary.used
  const aiDisclosed = useRecentAi ? ai.recent_90d.disclosed : ai.summary.disclosed

  function statusCount(name) {
    const found = (board.statuses || []).find((status) => status.name === name)
    return found ? found.count : 0
  }

  const ideaCount = statusCount("Idea")
  const ideaShare = board.open ? Math.round((ideaCount / board.open) * 100) : 0
  const reviewerCount = data.github.django.reviews.summary.reviewers_90d
  const previousReviewerCount = data.github.django.reviews.summary.reviewers_previous_90d
  const submitterCount = djangoSummary.pull_request_submitters_90d
  const previousSubmitterCount = djangoSummary.pull_request_submitters_previous_90d
  const submittersPerReviewer = reviewerCount ? submitterCount / reviewerCount : null
  const previousSubmittersPerReviewer = previousReviewerCount
    ? previousSubmitterCount / previousReviewerCount
    : null

  function createPreviousDelta(
    current,
    previous,
    unit,
    tone,
    title = "Compared with the previous 90 days",
  ) {
    const diff =
      unit === "pp" ? Math.round((current - previous) * 100) : Math.round(current - previous)
    const sign = diff >= 0 ? "+" : "-"
    const suffix = unit === "pp" ? "%" : ""
    const sentiment =
      diff === 0 || tone === "neutral"
        ? "flat"
        : diff > 0 === (tone !== "negative")
          ? "good"
          : "bad"
    return `<sub class="stat-delta delta-${sentiment}" title="${escapeHtml(title)}">${sign}${formatCount(Math.abs(diff))}${suffix}</sub>`
  }

  function createPreviousRatio(current, previous) {
    if (!Number.isFinite(current) || !Number.isFinite(previous)) return ""
    return `<sub class="stat-delta delta-flat" title="Compared with the previous 90 days">was ${formatRatio(previous)}</sub>`
  }

  const cards = [
    {
      accent: "amber",
      label: "GitHub contributors",
      href: "#active-contributors",
      value: formatCount(orgSummary.active_contributors["90d"]),
      sub: "Unique people across all django repositories",
      delta: createPreviousDelta(
        orgSummary.active_contributors["90d"],
        orgSummary.active_contributors.previous_90d,
      ),
    },
    {
      accent: "blue",
      label: "Reviewers and code submitters",
      href: "#reviewers-submitters",
      valueClass: "stat-value-pair",
      valueHtml: `${formatCount(reviewerCount)}${createPreviousDelta(reviewerCount, previousReviewerCount)} / ${formatCount(submitterCount)}${createPreviousDelta(submitterCount, previousSubmitterCount)}`,
      sub: `Unique people<br>${formatRatio(submittersPerReviewer)} submitters per reviewer${createPreviousRatio(submittersPerReviewer, previousSubmittersPerReviewer)}`,
    },
    {
      accent: "green",
      label: "Trac contributors",
      href: "#active-contributors",
      value: formatCount(tracSummary.active_contributors["90d"]),
      sub: "Unique people active in Trac",
      delta: createPreviousDelta(
        tracSummary.active_contributors["90d"],
        tracSummary.active_contributors.previous_90d,
      ),
    },
    {
      accent: "purple",
      label: "AI-assisted pull requests",
      href: "#ai-pull-requests",
      value: formatPercent(aiShare),
      sub: `Self-reported<br>${formatCount(aiUsed)} of ${formatCount(aiDisclosed)} disclosed`,
      delta: createPreviousDelta(aiShare, ai.previous_90d.used_share, "pp", "neutral"),
    },
    {
      accent: "coral",
      label: "Closed without patch",
      href: "#closed-without-patch",
      value: formatPercent(tracSummary.closed_without_patch_share_90d),
      sub: `${formatCount(tracSummary.closed_without_patch_90d)} of ${formatCount(tracSummary.closed_90d)} closed Trac tickets`,
      delta: createPreviousDelta(
        tracSummary.closed_without_patch_share_90d,
        tracSummary.closed_without_patch_share_previous_90d,
        "pp",
        "negative",
      ),
    },
    {
      accent: "cyan",
      label: "New feature backlog",
      href: "#proposals",
      value: formatCount(board.open),
      sub: `${formatCount(newFeatures.summary.opened_90d)} opened<br>${formatCount(newFeatures.summary.closed_90d)} closed<br>${formatCount(ideaCount)} in Idea (${formatCount(ideaShare)}% of open)`,
      delta: createPreviousDelta(
        newFeatures.summary.opened_90d,
        newFeatures.summary.closed_90d,
        undefined,
        "negative",
        "Opened minus closed in the last 90 days",
      ),
    },
  ]
  document.getElementById("stat-grid").innerHTML = cards
    .map(
      (card) => `<a class="stat-card accent-${card.accent}" href="${card.href}">
          <div class="stat-label">${escapeHtml(card.label)}</div>
          <div class="stat-value${card.valueClass ? ` ${card.valueClass}` : ""}">${card.valueHtml || `${escapeHtml(card.value)}${card.delta || ""}`}</div>
          <div class="stat-sub">${card.sub}</div>
        </a>`,
    )
    .join("")

  const contributorSources = [
    { label: "Trac", data: tracSummary.active_contributors },
    { label: "django/django", data: djangoSummary.active_contributors },
    {
      label: "Other django repositories",
      data: data.github.org.other.summary.active_contributors,
    },
  ]
  document.getElementById("contrib-stats").innerHTML = contributorSources
    .map(
      (source) => `<div class="mini-stat">
          <span class="mini-label">${escapeHtml(source.label)}</span>
          <span class="mini-value">${formatCount(source.data["90d"])}</span>
          <span class="mini-sub">30 days ${formatCount(source.data["30d"])}<br>1 year ${formatCount(source.data["365d"])}</span>
        </div>`,
    )
    .join("")

  document.getElementById("ai-stats").innerHTML = `
      <div class="mini-stat">
        <span class="mini-label">AI tools used</span>
        <span class="mini-value">${formatCount(ai.summary.used)}</span>
        <span class="mini-sub">last 90 days ${formatCount(ai.recent_90d.used)}</span>
      </div>
      <div class="mini-stat">
        <span class="mini-label">No AI tools</span>
        <span class="mini-value">${formatCount(ai.summary.not_used)}</span>
        <span class="mini-sub">last 90 days ${formatCount(ai.recent_90d.not_used)}</span>
      </div>
      <div class="mini-stat">
        <span class="mini-label">AI share of disclosed</span>
        <span class="mini-value">${formatPercent(ai.summary.used_share)}</span>
        <span class="mini-sub">last 90 days ${formatPercent(ai.recent_90d.used_share)}</span>
      </div>
    `

  const closedTotal = tracSummary.closed
  const fixedShare = closedTotal ? tracSummary.fixed / closedTotal : 0
  const notFixedShare = closedTotal ? tracSummary.closed_not_fixed / closedTotal : 0
  document.getElementById("resolution-stats").innerHTML = `
      <div class="mini-stat">
        <span class="mini-label">Fixed</span>
        <span class="mini-value">${formatCount(tracSummary.fixed)}</span>
        <span class="mini-sub">${formatPercent(fixedShare)} of closed</span>
      </div>
      <div class="mini-stat">
        <span class="mini-label">Closed without fix</span>
        <span class="mini-value">${formatCount(tracSummary.closed_not_fixed)}</span>
        <span class="mini-sub">${formatPercent(notFixedShare)} of closed</span>
      </div>
      <div class="mini-stat">
        <span class="mini-label">No resolution</span>
        <span class="mini-value">${formatCount(tracSummary.closed_no_resolution)}</span>
        <span class="mini-sub">closed with no resolution</span>
      </div>
    `

  document.getElementById("patch-stats").innerHTML = `
      <div class="mini-stat">
        <span class="mini-label">Without patch</span>
        <span class="mini-value">${formatPercent(tracSummary.closed_without_patch_share)}</span>
        <span class="mini-sub">${formatCount(tracSummary.closed_without_patch)} of ${formatCount(tracSummary.closed)} closed</span>
      </div>
      <div class="mini-stat">
        <span class="mini-label">With patch</span>
        <span class="mini-value">${formatCount(tracSummary.closed_with_patch)}</span>
        <span class="mini-sub">of ${formatCount(tracSummary.closed)} closed</span>
      </div>
      <div class="mini-stat">
        <span class="mini-label">Fixed without patch</span>
        <span class="mini-value">${formatCount(tracSummary.fixed_without_patch)}</span>
        <span class="mini-sub">fixed with patch ${formatCount(tracSummary.fixed_with_patch)}</span>
      </div>
    `

  const cveStreakElement = document.getElementById("cve-streak")
  const latestAdvisoryAgeDays = data.security?.cves?.summary?.latest_advisory_age_days
  if (cveStreakElement && latestAdvisoryAgeDays != null) {
    cveStreakElement.textContent =
      latestAdvisoryAgeDays === 1
        ? "1 day without incident."
        : `${formatCount(latestAdvisoryAgeDays)} days without incident.`
  }
}

function getInitials(name) {
  const nameParts = String(name || "")
    .trim()
    .split(/\s+/)
    .filter(Boolean)
  if (nameParts.length === 0) return "?"
  return nameParts
    .slice(0, 2)
    .map((part) => part[0].toUpperCase())
    .join("")
}

function createContributorInitials(name) {
  const initials = document.createElement("span")
  initials.className = "contributor-initials"
  initials.setAttribute("aria-hidden", "true")
  initials.textContent = getInitials(name)
  return initials
}

function createContributorItem(contributor) {
  const name = contributor.name || contributor.login || "Contributor"
  const listItem = document.createElement("li")
  listItem.className = "contributor-item"
  const avatar = document.createElement(contributor.profile_url ? "a" : "span")
  avatar.className = "contributor-avatar"
  avatar.title = name
  avatar.setAttribute("aria-label", contributor.profile_url ? `${name} on GitHub` : name)
  if (contributor.profile_url) {
    avatar.href = contributor.profile_url
    avatar.target = "_blank"
    avatar.rel = "noopener"
  }
  if (contributor.avatar_url) {
    const avatarImage = document.createElement("img")
    avatarImage.src = contributor.avatar_url
    avatarImage.alt = ""
    avatarImage.width = 60
    avatarImage.height = 60
    avatarImage.loading = "lazy"
    avatarImage.decoding = "async"
    avatarImage.addEventListener("error", () => {
      avatarImage.replaceWith(createContributorInitials(name))
    })
    avatar.append(avatarImage)
  } else {
    avatar.append(createContributorInitials(name))
  }
  listItem.append(avatar)
  return listItem
}

async function fetchContributorsData() {
  try {
    const response = await fetch("./data/contributors.json", { cache: "no-store" })
    if (!response.ok) return null
    return await response.json()
  } catch (error) {
    console.warn("Failed to load contributors.json", error)
    return null
  }
}

function renderContributors(data) {
  const group = document.getElementById("contributor-group")
  const list = document.getElementById("contributor-list")
  if (!group || !list) return
  const contributors = data?.contributors || []
  list.replaceChildren(...contributors.map(createContributorItem))
  group.hidden = contributors.length === 0
}

function createOpenItemsHtml(items, emptyText) {
  if (!items || !items.length) {
    return `<div class="proposal-item"><span style="color: var(--muted); font-size: 0.82rem">${escapeHtml(emptyText || "No open items.")}</span></div>`
  }
  return items
    .map((item) => {
      const labels = (item.labels || [])
        .slice(0, 4)
        .map((label) => `<span class="label-chip">${escapeHtml(label)}</span>`)
        .join("")
      return `<div class="proposal-item">
          <a href="${escapeHtml(item.url)}" target="_blank" rel="noopener">#${escapeHtml(item.number)} ${escapeHtml(item.title)}</a>
          <div class="proposal-meta">
            ${item.is_pull_request ? '<span class="pull-request-badge">Pull request</span>' : ""}
            <span>${escapeHtml(item.author || "ghost")}</span>
            <span>updated ${escapeHtml(item.updated || item.created || "n/a")}</span>
            ${item.comments ? `<span>${formatCount(item.comments)} comments</span>` : ""}
            ${labels}
          </div>
        </div>`
    })
    .join("")
}

function renderProposals(data) {
  const grid = document.getElementById("proposal-grid")
  const deps = data.proposals.repositories["django/deps"]
  const newFeatures = data.proposals.repositories["django/new-features"]

  function stageCount(name) {
    const found = (deps.stages || []).find((stage) => stage.stage === name)
    return found ? found.count : 0
  }

  const board = newFeatures.board

  function statusCount(name) {
    const found = (board.statuses || []).find((status) => status.name === name)
    return found ? found.count : 0
  }

  function labelCount(name) {
    const found = (newFeatures.labels || []).find((label) => label.name === name)
    return found ? found.count : 0
  }

  const depTotal = (deps.stages || []).reduce((sum, stage) => sum + stage.count, 0)
  const doneOrFinal = statusCount("Done") + stageCount("final")
  grid.innerHTML = `
      <article class="card proposal-card wide">
        <div class="card-head">
          <div>
            <h3>Combined process</h3>
            <p>Combines New Features board stages and DEP stages into one process.</p>
          </div>
          ${createDataSourceTag("blue", "GitHub", "chart-pipeline-waterfall", "Combined process")}
        </div>
        <div class="stat-inline">
          <div class="mini-stat"><span class="mini-label">Board items</span><span class="mini-value">${formatCount(board.total)}</span><span class="mini-sub">${formatCount(board.open)} open<br>${formatCount(board.done)} done</span></div>
          <div class="mini-stat"><span class="mini-label">DEP documents</span><span class="mini-value">${formatCount(depTotal)}</span><span class="mini-sub">${formatCount(deps.summary.open_pull_requests)} open pull requests</span></div>
          <div class="mini-stat"><span class="mini-label">Done / final</span><span class="mini-value">${formatCount(doneOrFinal)}</span><span class="mini-sub">board done and DEP final</span></div>
          <div class="mini-stat"><span class="mini-label">Oldest open idea</span><span class="mini-value">${formatCount(newFeatures.summary.oldest_open_days)} days</span><span class="mini-sub">started ${escapeHtml(newFeatures.summary.oldest_open)}</span></div>
        </div>
        <div class="chart" id="chart-pipeline-waterfall"></div>
        <div class="process-note">The chart maps DEP draft to refinement, DEP accepted to in progress, and DEP final to done. Needs maintainer currently has ${formatCount(statusCount("Needs maintainer (Django only)"))} items.</div>
      </article>
      <article class="card chart-card">
        <div class="card-head">
          <div>
            <h3>Labels on open new feature ideas</h3>
            <p>Top labels on open issues in django/new-features each month since April 2025. One issue can have more than one label.</p>
          </div>
          ${createDataSourceTag("blue", "GitHub", "chart-feature-labels", "Labels on open new feature ideas")}
        </div>
        <div class="chart compact" id="chart-feature-labels"></div>
      </article>
      <article class="card chart-card">
        <div class="card-head">
          <div>
            <h3>Open Trac new feature tickets</h3>
            <p>Accepted new feature tickets must first pass the New Features board or a DEP.</p>
          </div>
          ${createDataSourceTag("green", "Trac", "chart-nf-open", "Open Trac new feature tickets")}
        </div>
        <div class="chart compact" id="chart-nf-open"></div>
      </article>
      <article class="card proposal-card">
        <div class="card-head">
          <div>
            <h3><a href="${escapeHtml(deps.html_url)}" target="_blank" rel="noopener">${escapeHtml(deps.full_name)}</a></h3>
            <p>${escapeHtml(deps.description || "Django Enhancement Proposals")}. Current DEP stages from the DEP repository directories.</p>
          </div>
          ${createDataSourceTag("blue", "GitHub", "deps-card", "django/deps")}
        </div>
        <div class="proposal-stats">
          <div class="proposal-stat"><div class="label">Final</div><div class="value">${formatCount(stageCount("final"))}</div></div>
          <div class="proposal-stat"><div class="label">Accepted</div><div class="value">${formatCount(stageCount("accepted"))}</div></div>
          <div class="proposal-stat"><div class="label">Draft</div><div class="value">${formatCount(stageCount("draft"))}</div></div>
          <div class="proposal-stat"><div class="label">Open pull requests</div><div class="value">${formatCount(deps.summary.open_pull_requests)}</div></div>
        </div>
        <div class="process-heading">Open DEP pull requests and issues</div>
        <div class="proposal-list">${createOpenItemsHtml(deps.open_items, "No open DEP items.")}</div>
        <div class="process-note">The list shows ${formatCount(deps.open_items.length)} open items. Open pull requests are proposals in review.</div>
      </article>
      <article class="card proposal-card">
        <div class="card-head">
          <div>
            <h3><a href="${escapeHtml(newFeatures.html_url)}" target="_blank" rel="noopener">${escapeHtml(newFeatures.full_name)}</a></h3>
            <p>${escapeHtml(newFeatures.description || "New feature proposals")}. Current board stages from the public <a class="inline-link" href="${escapeHtml(board.url)}" target="_blank" rel="noopener">New Features board</a>.</p>
          </div>
          ${createDataSourceTag("blue", "GitHub", "new-features-card", "django/new-features")}
        </div>
        <div class="proposal-stats">
          <div class="proposal-stat"><div class="label">Open on board</div><div class="value">${formatCount(board.open)}</div></div>
          <div class="proposal-stat"><div class="label">Done</div><div class="value">${formatCount(board.done)}</div></div>
          <div class="proposal-stat"><div class="label">Needs team</div><div class="value">${formatCount(labelCount("Needs team"))}</div></div>
          <div class="proposal-stat"><div class="label">Oldest open idea</div><div class="value">${formatCount(newFeatures.summary.oldest_open_days)} days</div></div>
        </div>
        <div class="process-heading">Recently updated open ideas</div>
        <div class="proposal-list">${createOpenItemsHtml(newFeatures.open_items, "No open ideas.")}</div>
        <div class="process-note">This list shows the ${newFeatures.open_items.length} most recently updated of ${formatCount(newFeatures.summary.open_issues)} open issues.</div>
      </article>
    `
}

function applyStackTransitions(chart, transitionSpec) {
  if (!transitionSpec || !transitionSpec.series || !transitionSpec.series.length) return
  const dates = transitionSpec.dates || []
  const count = dates.length
  if (count < 2) return
  const grid = chart.getModel().getComponent("grid")
  const rect = grid.coordinateSystem.getRect()
  const x0 = chart.convertToPixel({ xAxisIndex: 0 }, 0)
  const x1 = chart.convertToPixel({ xAxisIndex: 0 }, 1)
  if (x0 == null || x1 == null) return
  const categoryWidth = x1 - x0
  if (!categoryWidth) return
  const barWidth = Math.min(transitionSpec.barMaxWidth || 14, categoryWidth * 0.8)
  const elements = []
  for (let j = 1; j < count; j += 1) {
    const leftCenter = chart.convertToPixel({ xAxisIndex: 0 }, j - 1)
    const rightCenter = chart.convertToPixel({ xAxisIndex: 0 }, j)
    if (leftCenter == null || rightCenter == null) continue
    if (leftCenter < rect.x || rightCenter > rect.x + rect.width) continue
    const leftX = leftCenter + barWidth / 2
    const rightX = rightCenter - barWidth / 2
    if (rightX <= leftX) continue
    let bottomLeft = 0
    let bottomRight = 0
    for (const layer of transitionSpec.series) {
      const leftValue = layer.data[j - 1] || 0
      const rightValue = layer.data[j] || 0
      const leftTopValue = bottomLeft + leftValue
      const rightTopValue = bottomRight + rightValue
      const leftBottomY = chart.convertToPixel({ yAxisIndex: 0 }, bottomLeft)
      const leftTopY = chart.convertToPixel({ yAxisIndex: 0 }, leftTopValue)
      const rightBottomY = chart.convertToPixel({ yAxisIndex: 0 }, bottomRight)
      const rightTopY = chart.convertToPixel({ yAxisIndex: 0 }, rightTopValue)
      if (leftBottomY != null && leftTopY != null && rightBottomY != null && rightTopY != null) {
        elements.push({
          type: "polygon",
          shape: {
            points: [
              [leftX, leftBottomY],
              [leftX, leftTopY],
              [rightX, rightTopY],
              [rightX, rightBottomY],
              [leftX, leftBottomY],
            ],
          },
          style: {
            fill: layer.color,
            opacity: transitionSpec.opacity == null ? 0.18 : transitionSpec.opacity,
          },
          silent: true,
          z: 1,
        })
      }
      bottomLeft = leftTopValue
      bottomRight = rightTopValue
    }
  }
  chart.setOption({ graphic: elements }, { replaceMerge: ["graphic"] })
}

function setChart(id, builder, transitionBuilder) {
  const element = document.getElementById(id)
  if (!element) return
  chartBuilders.set(id, builder)
  if (transitionBuilder) {
    chartTransitionBuilders.set(id, transitionBuilder)
  } else {
    chartTransitionBuilders.delete(id)
  }
  ensureChartActions(id)
  if (!element.hasAttribute("role")) {
    const title = element.closest(".card")?.querySelector("h3")?.textContent?.trim()
    element.setAttribute("role", "img")
    element.setAttribute("aria-label", title ? `${title} chart` : "Chart")
  }
  const localTimeline = LOCAL_TIMELINE_CHARTS.has(id)
  let chart = charts.get(id)
  if (!chart) {
    chart = echarts.init(element, null, { renderer: "canvas" })
    charts.set(id, chart)
    chart.on("datazoom", () => {
      const draw = transitionUpdaters.get(id)
      if (draw) draw()
      if (!localTimeline) {
        const monthRange = synchronizeTimeline(id)
        updateTimelineTooltip(id, monthRange || getTimelineMonthRange(chart))
        return
      }
      if (state.isSynchronizingTimeline) return
      const monthRange = getTimelineMonthRange(chart)
      if (monthRange && !isTimelineMonthRangeAligned(chart, monthRange)) {
        state.isSynchronizingTimeline = true
        try {
          applyTimelineMonthRange(chart, monthRange)
        } finally {
          state.isSynchronizingTimeline = false
        }
      }
      const option = chart.getOption()
      const zoom = Array.isArray(option.dataZoom) ? option.dataZoom[0] : null
      if (zoom && Number.isFinite(zoom.start) && Number.isFinite(zoom.end)) {
        state.localTimelineRanges.set(id, { start: zoom.start, end: zoom.end })
      }
      updateTimelineTooltip(id, monthRange)
    })
  }
  const colors = getChartColors()
  const option = builder(colors)
  const baseOption = option.baseOption || option
  baseOption.textStyle = {
    ...(baseOption.textStyle || {}),
    fontFamily: getComputedStyle(document.body).fontFamily,
  }
  if (globalThis.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    if (option.baseOption) option.baseOption.animation = false
    else option.animation = false
  }
  chart.setOption(option, true)
  if (localTimeline) {
    const storedRange = state.localTimelineRanges.get(id)
    if (storedRange) {
      chart.dispatchAction({
        type: "dataZoom",
        start: storedRange.start,
        end: storedRange.end,
      })
    }
  }
  if (transitionBuilder) {
    const transitionSpec = transitionBuilder(colors)

    function draw() {
      return applyStackTransitions(chart, transitionSpec)
    }

    transitionUpdaters.set(id, draw)
    globalThis.requestAnimationFrame(draw)
  } else {
    transitionUpdaters.delete(id)
  }
  if (!localTimeline) applyStoredTimelineMonthRange(chart)
}

function responsiveLayoutKey() {
  function width(id) {
    return document.getElementById(id)?.clientWidth || 0
  }

  function waterfallClass(value) {
    return value <= 560 ? 0 : value <= 900 ? 1 : 2
  }

  function treemapClass(value) {
    return value <= 520 ? 0 : value <= 900 ? 1 : 2
  }

  return [
    waterfallClass(width("chart-triage-queues")),
    waterfallClass(width("chart-pipeline-waterfall")),
    width("chart-open-type") <= 460 ? 0 : 1,
    width("chart-open-flags") <= 460 ? 0 : 1,
    treemapClass(width("chart-components")),
    width("chart-calendar") < 560 ? 0 : 1,
  ].join("|")
}

function renderResponsiveCharts() {
  initializeTimelineState()
  const { trac } = state.data
  setChart("chart-calendar", (colors, dimensions) =>
    createCalendarOption(colors, state.data, dimensions),
  )
  setChart("chart-open-type", (colors) => createOpenTypeOption(colors, trac.summary))
  setChart("chart-open-flags", (colors) => createOpenFlagsOption(colors, trac.summary))
  setChart("chart-components", (colors) => createComponentsOption(colors, trac.summary))
  setChart("chart-triage-queues", (colors) => createTriageQueuesOption(colors, trac))
  setChart("chart-pipeline-waterfall", (colors) =>
    createPipelineWaterfallOption(colors, state.data),
  )
  const funding = state.data.funding || {}
  setChart("chart-funding-history", (colors) =>
    createFundingHistoryOption(colors, funding.dsf?.filings || []),
  )
  setChart("chart-funding-revenue", (colors) =>
    createFundingRevenueOption(colors, funding.dsf?.annual_report, funding.dsf?.filings || []),
  )
  setChart("chart-funding-spending", (colors) =>
    createFundingSpendingOption(colors, funding.dsf?.annual_report),
  )
  setChart("chart-funding-balance", (colors) =>
    createFundingBalanceOption(colors, funding.dsf?.balance_history || []),
  )
  setChart("chart-critical-funding", (colors) =>
    createCriticalFundingOption(colors, funding.critical_projects || {}),
  )
}

function renderCharts() {
  if (!state.data) return
  initializeTimelineState()
  const { github, trac, security } = state.data
  const releases = state.data.events?.releases || []
  const months = state.timelineMonths
  const tracMonthly = alignMonthly(trac.monthly, months)
  const djangoMonthly = alignMonthly(github.django.monthly, months)
  const orgMonthly = alignMonthly(github.org.monthly, months)
  const otherMonthly = alignMonthly(github.org.other.monthly, months)
  const reviewsMonthly = alignMonthly(github.django.reviews?.monthly, months)
  const aiMonthly = alignMonthly(github.django.ai?.monthly, months)
  const cvesMonthly = alignMonthly(security?.cves?.monthly, months)
  const notSecurityMonthly = alignMonthly(security?.trac_not_security?.monthly, months)
  const fellowship = state.data.fellowship
  const alignedFellowship = fellowship
    ? { ...fellowship, monthly: alignFellowshipMonthly(fellowship, months) }
    : null
  const resolutionMonthly = (trac.resolution_monthly || []).map((row) => ({
    ...row,
    data: alignValues(months, trac.monthly.dates, row.data),
  }))
  const alignedTrac = {
    ...trac,
    monthly: tracMonthly,
    resolution_monthly: resolutionMonthly,
  }
  const alignedDjango = {
    ...github.django,
    monthly: djangoMonthly,
    reviews: { ...github.django.reviews, monthly: reviewsMonthly },
    ai: { ...github.django.ai, monthly: aiMonthly },
  }
  const alignedOrg = {
    ...github.org,
    monthly: orgMonthly,
    other: { ...github.org.other, monthly: otherMonthly },
  }
  const alignedSecurity = {
    cves: { ...(security?.cves || {}), monthly: cvesMonthly },
    trac_not_security: {
      ...(security?.trac_not_security || {}),
      monthly: notSecurityMonthly,
    },
  }
  const alignedData = {
    ...state.data,
    trac: alignedTrac,
    github: { ...github, django: alignedDjango, org: alignedOrg },
  }
  setChart("chart-trac-flow", (colors) =>
    createFlowOption(colors, tracMonthly, { monthsBack: 12, releases }),
  )
  setChart("chart-django-flow", (colors) =>
    createFlowOption(colors, djangoMonthly, { monthsBack: 12, releases }),
  )
  setChart("chart-org-flow", (colors) =>
    createFlowOption(colors, orgMonthly, { monthsBack: 12, releases }),
  )
  setChart(
    "chart-security-work",
    (colors) => createSecurityWorkOption(colors, alignedSecurity, releases),
    (colors) => ({
      dates: cvesMonthly.dates,
      barMaxWidth: 14,
      opacity: 0.16,
      series: [
        { data: cvesMonthly.published || [], color: colors.coral },
        { data: notSecurityMonthly.opened || [], color: colors.purple },
      ],
    }),
  )
  setChart(
    "chart-cves",
    (colors) => createCveOption(colors, alignedSecurity.cves, releases),
    (colors) => ({
      dates: cvesMonthly.dates,
      barMaxWidth: 14,
      opacity: 0.18,
      series: [{ data: cvesMonthly.published || [], color: colors.coral }],
    }),
  )
  setChart("chart-not-security", (colors) =>
    createNotSecurityOption(colors, alignedSecurity.trac_not_security, releases),
  )
  setChart(
    "chart-pr-outcomes",
    (colors) => createPullRequestOutcomesOption(colors, djangoMonthly, releases),
    (colors) => ({
      dates: djangoMonthly.dates,
      barMaxWidth: 14,
      opacity: 0.18,
      series: [
        { data: djangoMonthly.resolved, color: colors.green },
        { data: djangoMonthly.closed_without_merge, color: colors.coral },
      ],
    }),
  )
  setChart("chart-ticket-age-scatter", (colors) =>
    createTicketAgeScatterOption(colors, state.data.scatter),
  )
  setChart("chart-code-half-life", (colors) =>
    createCodeHalfLifeOption(colors, state.data.code_half_life),
  )
  setChart("chart-contributor-tenure", (colors) =>
    createContributorTenureOption(colors, state.data.contributor_tenure),
  )
  setChart("chart-contributors", (colors) =>
    createContributorsOption(colors, alignedData, releases),
  )
  setChart("chart-reviewers-submitters", (colors) =>
    createReviewersSubmittersOption(colors, alignedDjango, releases),
  )
  setChart(
    "chart-reviews",
    (colors) => createReviewsOption(colors, alignedDjango.reviews, releases),
    (colors) => {
      const monthly = alignedDjango.reviews?.monthly || { dates: [] }
      return {
        dates: monthly.dates || [],
        barMaxWidth: 14,
        opacity: 0.16,
        series: [
          { data: monthly.fellows || [], color: colors.amber },
          { data: monthly.org_members || [], color: colors.green },
          { data: monthly.non_members || [], color: colors.blue },
        ],
      }
    },
  )
  if (alignedFellowship) {
    setChart(
      "chart-fellowship-workload",
      (colors) => createFellowshipWorkloadOption(colors, alignedFellowship, releases),
      (colors) => {
        const monthly = alignedFellowship.monthly || { dates: [] }
        return {
          dates: monthly.dates || [],
          barMaxWidth: 14,
          opacity: 0.16,
          series: [
            { data: monthly.pull_requests_reviewed || [], color: colors.amber },
            { data: monthly.trac_tickets_triaged || [], color: colors.blue },
            { data: monthly.security_work || [], color: colors.coral },
          ],
        }
      },
    )
  }
  setChart(
    "chart-ai",
    (colors) => createAiOption(colors, alignedDjango.ai, releases),
    (colors) => {
      const shares = createAiShareSeries(alignedDjango.ai)
      return {
        dates: alignedDjango.ai.monthly.dates,
        barMaxWidth: 20,
        opacity: 0.18,
        series: [
          { data: shares.used, color: colors.purple },
          { data: shares.not_used, color: colors.cyan },
          { data: shares.undisclosed, color: colors.slate },
        ],
      }
    },
  )
  setChart(
    "chart-patch",
    (colors) => createPatchOption(colors, alignedTrac, releases),
    (colors) => ({
      dates: alignedTrac.monthly.dates,
      barMaxWidth: 14,
      opacity: 0.18,
      series: [
        { data: alignedTrac.monthly.closed_with_patch, color: colors.green },
        { data: alignedTrac.monthly.closed_without_patch, color: colors.coral },
      ],
    }),
  )
  setChart(
    "chart-resolution",
    (colors) => createResolutionOption(colors, alignedTrac, releases),
    (colors) => {
      const palette = {
        fixed: colors.green,
        invalid: colors.slate,
        duplicate: colors.amber,
        wontfix: colors.coral,
        worksforme: colors.cyan,
        needsinfo: colors.purple,
        needsnewfeatureprocess: colors.blue,
        unset: colors.indigo,
      }
      return {
        dates: alignedTrac.monthly.dates,
        barMaxWidth: 14,
        opacity: 0.16,
        series: alignedTrac.resolution_monthly.map((row) => ({
          data: row.data,
          color: palette[row.resolution] || colors.slate,
        })),
      }
    },
  )
  setChart("chart-nf-open", (colors) => createNewFeatureOption(colors, alignedTrac, releases))
  setChart(
    "chart-feature-labels",
    (colors) =>
      createFeatureLabelsOption(
        colors,
        state.data.proposals.repositories["django/new-features"],
        releases,
      ),
    (colors) => {
      const repository = state.data.proposals.repositories["django/new-features"]
      const palette = getFeatureLabelColors(colors)
      return {
        dates: repository.label_monthly.dates,
        barMaxWidth: 18,
        opacity: 0.16,
        series: repository.label_monthly.series.map((row) => ({
          data: row.data,
          color: palette[row.name] || colors.slate,
        })),
      }
    },
  )
  renderResponsiveCharts()
  charts.forEach((chart) => chart.resize())
  state.layoutKey = responsiveLayoutKey()
}

function bindControls() {
  globalThis.addEventListener("pointerdown", startTimelineDrag, true)
  globalThis.addEventListener("pointermove", moveTimelineDrag, true)
  globalThis.addEventListener("pointerup", stopTimelineDrag, true)
  globalThis.addEventListener("pointercancel", stopTimelineDrag, true)
  globalThis.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
    if (state.data) renderCharts()
  })

  let resizeTimer = 0
  globalThis.addEventListener("resize", () => {
    globalThis.clearTimeout(resizeTimer)
    resizeTimer = globalThis.setTimeout(() => {
      if (!state.data) return
      charts.forEach((chart) => chart.resize())
      const layoutKey = responsiveLayoutKey()
      if (layoutKey !== state.layoutKey) {
        state.layoutKey = layoutKey
        renderResponsiveCharts()
      } else {
        setChart("chart-calendar", (colors, dimensions) =>
          createCalendarOption(colors, state.data, dimensions),
        )
      }
      transitionUpdaters.forEach((draw) => draw())
    }, 120)
  })
}

function scrollToHash() {
  if (!globalThis.location.hash) return
  const target = document.getElementById(decodeURIComponent(globalThis.location.hash.slice(1)))
  if (target) target.scrollIntoView()
}

async function boot() {
  bindControls()
  bindDataNotesDialog()
  enhanceHeadings()
  try {
    const contributorsRequest = fetchContributorsData()
    await fetchDashboardData()
    renderSummary(state.data)
    renderProposals(state.data)
    renderContributors(await contributorsRequest)
    enhanceHeadings()
    renderCharts()
    scrollToHash()
  } catch (error) {
    console.error(error)
    const banner = document.getElementById("error-banner")
    banner.hidden = false
    banner.textContent = `The page failed to load the dashboard data: ${error.message}. Serve the site over HTTP to load the JSON files.`
    document.getElementById("freshness-text").textContent = "Data unavailable"
  }
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", boot)
} else {
  boot()
}
