# 18 — Premium Windows UI Implementation

## Technology

Target:
- PySide6;
- Qt Model/View patterns;
- custom reusable components where needed;
- worker abstraction for background tasks.

## Design system components

Build these before feature screens:
- AppShell
- Sidebar
- TopBar
- StatusBar
- PageHeader
- MetricCard
- DataTable
- FilterBar
- SearchBox
- PrimaryButton
- SecondaryButton
- DangerButton
- FormField
- DatePicker
- ComboBox
- Modal/Dialog
- Toast
- NotificationCenter
- EmptyState
- LoadingState
- ErrorState
- OfflineBanner
- SyncIndicator
- ChartCard
- RiskBadge
- HealthScore
- Timeline
- CommandPalette

## Performance

UI components must not perform:
- database scans;
- ML inference;
- network requests;
- report generation

on the GUI thread.

## Visual QA

Each major screen must be reviewed for:
- alignment;
- spacing;
- typography;
- hierarchy;
- keyboard focus;
- dark mode;
- scaling;
- empty states;
- long text;
- large numbers;
- large datasets;
- error states.

## Windows requirements

Test:
- Windows 10;
- Windows 11;
- 100% scaling;
- 125%;
- 150%;
- 200%;
- standard laptop resolutions;
- high-DPI monitors.
