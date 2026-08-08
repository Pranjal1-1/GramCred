# 05 — UI/UX Specification

## Design objective

GramCred must look and feel like premium professional Windows software.

Target qualities:
- modern;
- distinctive;
- calm;
- data-dense without clutter;
- fast;
- accessible;
- consistent;
- native-feeling.

## Design language

Use a GramCred design system inspired by modern Fluent-style Windows principles without copying another product.

Define tokens before screens:
- colors;
- typography;
- spacing;
- radii;
- elevation;
- borders;
- icon sizes;
- control heights;
- animation durations;
- focus states.

## Required screens

1. Welcome / first-run
2. Login
3. Device approval
4. Workspace selection
5. Dashboard
6. Enterprise list
7. Enterprise details
8. Financial overview
9. Transaction list
10. Transaction editor
11. Import center
12. Data quality
13. Forecast center
14. Forecast detail
15. Risk center
16. Risk detail
17. Analytics
18. Reports
19. Notification center
20. Document vault
21. Sync center
22. Backup/recovery
23. Devices
24. Security center
25. Settings
26. Admin center
27. Developer/health center
28. Command palette
29. AI assistant (later V1.x/V2 depending scope)

## UX states

Every major screen must specify:
- loading;
- empty;
- populated;
- offline;
- syncing;
- sync failed;
- permission denied;
- validation error;
- server unavailable;
- stale data;
- success.

## UI rules

- Never block the UI thread for heavy work.
- Never show raw exception traces to normal users.
- Destructive actions require clear confirmation.
- Financial deletion should usually become correction/archive rather than hard deletion.
- Never rely only on color to communicate state.
- Provide keyboard navigation.
- Use consistent terminology.

## Main navigation

Dashboard
Enterprises
Financials
Forecasting
Risk
Analytics
Reports
Documents
Knowledge (future)
AI (future)
Administration
Settings

## Premium details

Use:
- subtle motion;
- skeleton/loading states;
- smooth transitions;
- clear typography;
- excellent number formatting;
- responsive charts;
- contextual actions;
- command palette;
- global search.

Do not use:
- excessive gradients;
- excessive animation;
- meaningless glassmorphism;
- tiny text;
- giant rounded cards everywhere;
- inconsistent icons.
