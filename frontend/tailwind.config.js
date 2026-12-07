/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Clean modern dark palette (Trophies Hunter-inspired)
        ink: {
          950: "#0a0d14",
          900: "#0e121b",
          850: "#121826",
          800: "#161d2e",
          700: "#1e2740",
          600: "#2a3654",
        },
        line: "#232c42",
        accent: {
          DEFAULT: "#5b8cff",
          soft: "#3a5bd0",
          // Second stop of the accent gradient (buttons, progress fill,
          // wordmark): a violet that keeps the blue reading as the brand hue
          // while giving flat surfaces something to travel across.
          violet: "#8b5cf6",
        },
        good: "#3ecf8e",
        warn: "#f0b429",
        muted: "#7c8aa5",
        faint: "#4d5a75",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "Segoe UI", "sans-serif"],
      },
      borderRadius: {
        card: "12px",
      },
      // One soft accent halo, used on hover lifts and on the primary button.
      // The 1px ring at 14% is what keeps the element from looking pasted on;
      // the wide drop is the actual glow.
      boxShadow: {
        glow: "0 0 0 1px rgba(91, 140, 255, 0.14), 0 12px 32px -12px rgba(91, 140, 255, 0.45)",
      },
      keyframes: {
        // Content that arrives on a tab switch slides up a few pixels rather
        // than snapping in. Small enough to stay out of the way of the text.
        "fade-up": {
          "0%": { opacity: "0", transform: "translateY(8px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        // Opacity-only variant for containers that must never carry a
        // transform: with fill-mode "both" a transformed element keeps its
        // transform forever, and a transformed ancestor becomes the
        // containing block for fixed-position descendants — which is how
        // GameDetailPage's full-screen backdrop got pinned to <main>.
        fade: {
          "0%": { opacity: "0" },
          "100%": { opacity: "1" },
        },
      },
      animation: {
        "fade-up": "fade-up 300ms ease-out both",
        fade: "fade 300ms ease-out both",
      },
    },
  },
  plugins: [],
};
