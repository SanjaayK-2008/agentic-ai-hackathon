import React from "react";
import { tokens } from "../style/tokens";

interface TextInputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label: string;
  error?: string;
}

export const TextInput: React.FC<TextInputProps> = ({ label, error, id, style, ...props }) => {
  const inputId = id || label.toLowerCase().replace(/\s+/g, "-");
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: tokens.spacing.xs }}>
      <label htmlFor={inputId} style={{ color: tokens.colors.text, fontSize: "14px" }}>
        {label}
      </label>
      <input
        id={inputId}
        aria-invalid={!!error}
        style={{
          padding: tokens.spacing.sm,
          borderRadius: tokens.radii.sm,
          border: `1px solid ${error ? tokens.colors.danger : tokens.colors.border}`,
          backgroundColor: tokens.colors.background,
          ...style,
        }}
        {...props}
      />
      {error && <span style={{ color: tokens.colors.danger, fontSize: "12px" }}>{error}</span>}
    </div>
  );
};
