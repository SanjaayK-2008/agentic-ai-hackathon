import React from "react";
import { tokens } from "../style/tokens";

interface PrimaryButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  label: string;
  isLoading?: boolean;
}

export const PrimaryButton: React.FC<PrimaryButtonProps> = ({
  label,
  isLoading = false,
  disabled,
  style,
  ...props
}) => {
  return (
    <button
      disabled={disabled || isLoading}
      style={{
        backgroundColor: tokens.colors.primary,
        color: tokens.colors.background,
        padding: `${tokens.spacing.sm} ${tokens.spacing.md}`,
        borderRadius: tokens.radii.md,
        border: "none",
        cursor: disabled || isLoading ? "not-allowed" : "pointer",
        ...style,
      }}
      aria-busy={isLoading}
      {...props}
    >
      {isLoading ? "Loading..." : label}
    </button>
  );
};
