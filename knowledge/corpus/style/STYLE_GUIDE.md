# Style Guide

## Colors & Spacing
- **Colors**: Primary (`#2563eb`), Surface (`#f8fafc`), Danger (`#dc2626`), Success (`#16a34a`).
- **Spacing**: `xs` (4px), `sm` (8px), `md` (16px), `lg` (24px).
- Use `tokens.ts` variables exclusively for margins, padding, and colors.

## Component Usage
- **PrimaryButton**: Main user actions (submit, pay, confirm). Use `isLoading` during async calls.
- **TextInput**: Single-line form input with label and inline `error` message.
- **Card**: Group related content sections or dashboards on a `surface` background.
- **Modal**: Critical confirmations or flows requiring focus before returning.
- **Toast**: Brief non-blocking notifications for success (`kind="success"`) or failure.

## Accessibility
- All buttons and inputs must have visible focus and descriptive accessible labels.
- Modals require `aria-modal="true"` and `role="dialog"`.
- Toasts use `role="status"` with `aria-live="polite"`.
- Form inputs link labels to inputs via `htmlFor`/`id` and flag errors with `aria-invalid`.
