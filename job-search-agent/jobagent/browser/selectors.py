"""Naukri selector candidates. Every selector has fallbacks; collectors log
and skip rather than crash when the DOM changes. Verify in Phase 4 (RUNBOOK.md).
"""

NAUKRI = {
    "logged_in": "a[href*='/mnjuser/profile'], .nI-gNb-drawer__icon, div.sticky-header",
    "job_card": "div.cust-job-tuple, article.jobTuple, div.srp-jobtuple-wrapper, .jobTuple",
    "card_title": "a.title, a.jobTitle, a[href*='job-listings']",
    "card_company": "a.subTitle, .companyInfo a, .comp-name",
    "card_location": ".location, .locWdth, span.loc",
    "card_posted": "span.job-post-day, .type, .postedDate, span.freshness",
    "card_salary": ".salary, .sal, span.sal",
    "card_experience": ".experience, .expwdth, span.exp",
    # Ground truth 2026-09-28 (live view page): the description div carries a
    # CSS-module class CONTAINING dang-inner-html
    # (<div class="styles_JDC__dang-inner-html__h0K4t">), and the apply control
    # is <button id="company-site-button"> — tag-agnostic #id selectors only.
    "detail_description": ".job-desc, section.job-desc, .dang-inner-html, [class*='dang-inner-html']",
    "apply_button": "#apply-button, .apply-button, #company-site-button",
    "in_platform_apply": "#apply-button",
    "company_site_apply": "#company-site-button",
    # Observed live 2026-10-08: Naukri replaces the apply button with
    # <span id="already-applied" class="... already-applied">Applied</span>
    # once the account has applied (manually or otherwise). Not a failure —
    # it means there is nothing left to do for this job.
    "already_applied": "#already-applied, .already-applied",
    "next_page": "a.paginationNext, a[title='Next']",
}