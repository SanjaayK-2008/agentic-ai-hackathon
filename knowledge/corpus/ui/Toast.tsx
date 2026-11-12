import React from "react";
import { tokens } from "../style/tokens";

interface ToastProps {
  message: string;
  kind?: "success" | "danger";
}

export const Toast: React.FC<ToastProps> = ({ message, kind = "success" }) => {
  const bg = kind === "danger" ? tokens.colors.danger : tokens.colors.success;
  return (
    <div
      role="status"
      aria-live="polite"
      style={{
        position: "fixed",
        bottom: tokens.spacing.md,
        right: tokens.spacing.md,
        backgroundColor: bg,
        color: tokens.colors.background,
        padding: `${tokens.spacing.sm} ${tokens.spacing.md}`,
        borderRadius: tokens.radii.sm,
      }}
    >
      {message}
    </div>
  );
};
