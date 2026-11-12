export const tokens = {
  colors: {
    primary: "#2563eb",
    primaryHover: "#1d4ed8",
    background: "#ffffff",
    surface: "#f8fafc",
    text: "#0f172a",
    muted: "#64748b",
    danger: "#dc2626",
    success: "#16a34a",
    border: "#e2e8f0",
  },
  spacing: {
    xs: "4px",
    sm: "8px",
    md: "16px",
    lg: "24px",
  },
  radii: {
    sm: "4px",
    md: "8px",
    lg: "12px",
  },
} as const;

export type Tokens = typeof tokens;
