# GramCred — Claude Project Instructions

Read `README_FIRST.md` and all files under `docs/` before implementing major work.

The project is an offline-first, security-sensitive Windows financial intelligence application.

Use `docs/20_CLAUDE_OPUS_BUILD_INSTRUCTIONS.md` as the implementation contract.

Never treat this as a hackathon prototype.

Do not implement future phases early.

Protect financial data and preserve backward compatibility.

Before any destructive migration, security-sensitive change, cryptographic design change, or sync model change, create/review an ADR.

At the end of each phase:
- run tests;
- verify the application starts;
- update docs;
- update `DECISIONS.md`;
- report exactly what changed and what remains.

If the original GramCred proposal conflicts with this engineering package, preserve the original proposal's product intent but follow this package for engineering decisions unless the user explicitly changes them.
