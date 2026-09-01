# Handover email (ready to send)

> Copy the block below into your email client. Fill in the recipients —
> no distribution list was invented on your behalf. Suggested recipients:
> IT/support (e.g. Isuru), Portal Administrators, and any stakeholders who
> should know the new addresses are live.

---

**To:** *(fill in — e.g. IT / support team, Portal Administrators, stakeholders)*
**Subject:** Customer Portal V2 — release + handover, 2026-09-02

Hi all,

Customer Portal V2 has been updated across Dev, UAT, and Production, and
each environment now has its own branded web address. Summary and
documents below.

**What's new**

- Business Partner and Client Manager access is now derived and kept
  current automatically (currently active in Dev; deployed but
  intentionally dormant in UAT/Production pending a rollout decision).
- Portal Administrators can now preview the portal as it will appear to
  someone who is entitled to access but hasn't signed in yet.
- The Dashboard's News & Updates section has been refreshed to match the
  reviewed UAT design, with full keyboard and accessibility support.
- The logo now links back to the Dashboard from anywhere.
- Business Partners now see that reflected in their profile.

**New web addresses**

| Environment | Address |
|---|---|
| **Production** | https://customerportal.dijitalteam.com |
| UAT (internal only) | https://customerportal-uat.dijitalteam.com |
| Dev (internal only) | https://customerportal-dev.dijitalteam.com |

Each has a valid HTTPS certificate and Microsoft sign-in configured. The
previous `.azurewebsites.net` addresses continue to work as well.

**Documents for you**

- **Release notes** (what changed, plain language): `docs/RELEASE_NOTES.md`
- **User Manual** (how to use the portal, all roles): `docs/USER_MANUAL.md`
  — also attached as Word and PDF. Note: this is a v1.0 **draft** — the
  written guidance is complete, but 12 of its screenshots are still
  pending a signed-in capture session, clearly marked as such in the
  document. Nothing has been faked or approximated.
- **Technical handover** (for engineering/on-call): `docs/TECHNICAL_HANDOVER.md`
- **Environment release record** (what's deployed where, kept current
  on every deployment): `docs/ENVIRONMENT_RELEASES.md`

**What we'd like from you**

1. If you're able, a short signed-in walkthrough of Production at the new
   address, so we can complete the remaining User Manual screenshots and
   close out role-based verification.
2. Let us know if the new address should be announced more widely, or if
   you'd like a short live walkthrough first.

Please don't reply with any password, sign-in link, or employee data
export — for anything sensitive, use the designated Dijital Team
application support channel instead.

Happy to answer any questions.

Thanks,
*(your name)*
Dijital Team
