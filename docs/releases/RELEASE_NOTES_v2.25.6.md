# Customer Portal v2.25.6: Privacy Hotfix

**Type:** PATCH. No database, API behaviour, permission or configuration changes.

## What changed
- Removed all 28 legacy User Guide screenshots from publicly served files. They could be opened without signing in.
- The User Guide shows a short text note where a screenshot appeared. Its written guidance, search and navigation are unchanged, and so are Guided Tours.
- Browser tests now save screenshots to a Git-ignored folder instead of a public one.
- New tests fail if guide images return to public files, if app code uses the old image paths, or if a browser test writes to the public folder.

## Remaining risk
Removing the images from the live sites does not remove them from Git history, older release packages, or any existing caches or copies. Redeploying v2.25.5 or an earlier release that includes the images would make them public again. If there is a problem with this release, fix forward or remove the images before redeploying.

## Next
Updated screenshots will return in a later release, with access controlled by sign-in and permissions.
