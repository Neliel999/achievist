import { useEffect, useState } from "react";
import { ArrowUp } from "lucide-react";
import { useMotionReduced } from "../lib/motion";

export function BackToTop() {
  const [visible, setVisible] = useState(false);
  const reduced = useMotionReduced();

  useEffect(() => {
    const onScroll = () => setVisible(window.scrollY > 600);
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  if (!visible) return null;

  return (
    <button
      onClick={() => window.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" })}
      title="Back to top"
      aria-label="Back to top"
      className="fixed bottom-6 right-6 z-40 flex h-11 w-11 items-center justify-center rounded-full bg-accent text-white shadow-lg transition hover:bg-accent/90"
    >
      <ArrowUp size={20} />
    </button>
  );
}
