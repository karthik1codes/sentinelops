import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./hooks/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: {
          950: "#070b14",
          900: "#0b1220",
          850: "#0f172a",
          800: "#131c2e",
          700: "#1e293b",
          600: "#334155",
        },
        accent: {
          cyan: "#22d3ee",
          teal: "#2dd4bf",
          amber: "#fbbf24",
          rose: "#fb7185",
        },
      },
      boxShadow: {
        panel: "0 12px 40px rgba(0,0,0,0.35)",
      },
      fontFamily: {
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
    },
  },
  plugins: [],
};

export default config;
