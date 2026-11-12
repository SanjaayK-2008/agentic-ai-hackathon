import React from "react";
import { tokens } from "../style/tokens";

interface CardProps {
  title?: string;
  children: React.ReactNode;
}

export const Card: React.FC<CardProps> = ({ title, children }) => {
  return (
    <div
      style={{
        backgroundColor: tokens.colors.surface,
        border: `1px solid ${tokens.colors.border}`,
        borderRadius: tokens.radii.md,
        padding: tokens.spacing.md,
      }}
    >
      {title && (
        <h3 style={{ margin: `0 0 ${tokens.spacing.sm} 0`, color: tokens.colors.text }}>
          {title}
        </h3>
      )}
      {children}
    </div>
  );
};
