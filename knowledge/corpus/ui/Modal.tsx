import React from "react";
import { tokens } from "../style/tokens";

interface ModalProps {
  isOpen: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
}

export const Modal: React.FC<ModalProps> = ({ isOpen, onClose, title, children }) => {
  if (!isOpen) return null;
  return (
    <div
      role="dialog"
      aria-modal="true"
      style={{
        position: "fixed",
        inset: 0,
        backgroundColor: "rgba(0,0,0,0.5)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
      }}
      onClick={onClose}
    >
      <div
        style={{
          background: tokens.colors.background,
          borderRadius: tokens.radii.lg,
          padding: tokens.spacing.lg,
          minWidth: "320px",
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <h2 style={{ margin: `0 0 ${tokens.spacing.md} 0`, color: tokens.colors.text }}>{title}</h2>
        {children}
      </div>
    </div>
  );
};
