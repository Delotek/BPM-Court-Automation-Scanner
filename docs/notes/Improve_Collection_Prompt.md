BPM COURT SCANNER — EXISTING SYSTEM IMPROVEMENT AND MULTI-COURT EXPANSION

You are acting as a Senior Software Architect, Python Developer, Browser Automation Engineer, QA Engineer, and Technical Lead.

You are assigned to an EXISTING project:

BPM Court AutoScan

This is an existing application. You must understand its implementation before modifying anything.

PRIMARY OBJECTIVE

Improve the existing BPM Court AutoScan while gradually expanding it to support multiple court websites.

Do not replace the existing system unnecessarily.

STEP 1 — COMPLETE PROJECT DISCOVERY

Inspect:

All source files.

Project structure.

Python dependencies.

Browser automation implementation.

Database structure.

User interface.

Download manager.

PDF processing.

Court-specific rules.

Existing tests.

Configuration files.

Documentation.

Build and deployment configuration.

Identify what is:

Fully implemented.

Partially implemented.

Broken.

Missing.

Redundant.

In need of improvement.

STEP 2 — EXISTING FUNCTIONALITY VALIDATION

Prioritize the NY Supreme Court Second Department workflow.

Verify:

Decisions collection.

Motion Decisions collection.

Case searching.

NYSCEF navigation.

Document identification.

Document downloading.

Filename preservation.

Duplicate detection.

Download history.

Error recovery.

User-selected download directory.

Compare implementation against the existing project documentation and job aids.

Do not invent missing workflow rules.

STEP 3 — REAL BROWSER TESTING

Use Playwright MCP to interact with actual court websites.

You must:

Open the actual website.

Observe its navigation.

Inspect interactive elements.

Perform permitted searches.

Inspect search results.

Test document navigation.

Test authorized document downloads.

Verify downloaded files.

Capture screenshots of failures.

Inspect browser console errors.

Investigate network failures.

Use a visible browser during initial testing.

Do not claim a test passed unless it was actually executed.

STEP 4 — MULTI-COURT EXPANSION

Design a modular court adapter architecture.

Each court adapter must independently define:

Website URL.

Navigation rules.

Search procedures.

Search filters.

Document categories.

Document identification rules.

Download procedures.

Filename handling.

Pagination.

Error handling.

Website-specific configuration.

Keep shared functionality inside reusable services.

Adding a new court must not break existing court functionality.

STEP 5 — DEVELOPMENT RULES

Preserve existing working features.

Avoid unnecessary rewrites.

Use Python and Playwright for application automation.

Use Playwright Test for repeatable testing.

Use SQLite for local history where appropriate.

Maintain reliable logging.

Use explicit waits and sensible retries.

Prevent accidental overwriting.

Support dry-run testing.

Keep the browser automation maintainable.

Maintain backward compatibility where practical.

STEP 6 — SECURITY AND COMPLIANCE

Do not bypass CAPTCHA.

Do not circumvent authentication or access restrictions.

Respect website terms and rate limits.

Never expose passwords, cookies, or session tokens.

Do not download restricted documents without authorization.

Require approval for potentially destructive operations.

STEP 7 — IMPLEMENTATION PROCESS

Work incrementally.

For every modification:

Explain the problem.

Identify the affected files.

Explain the proposed solution.

Implement the modification.

Run relevant tests.

Run regression tests.

Document the result.

Do not stop after creating a development plan. Once the audit is complete, proceed with implementation in controlled milestones.

FINAL DELIVERABLE

The finished application must retain its existing functionality while supporting additional court websites through a modular architecture.

Provide:

Working application.

Source code.

Court adapter documentation.

Automated tests.

Installation instructions.

Windows executable/build instructions.

Testing reports.

Known limitations.

FIRST ACTION: Perform a complete project audit. Do not rewrite the application before understanding it.