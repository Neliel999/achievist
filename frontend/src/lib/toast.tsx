import { toast, Toaster } from "sonner";
import { Trophy } from "lucide-react";
import { imgUrl, imgUrlFallback } from "./imgUrl";

/**
 * Toast API over sonner (Calino does the same with a lib/toast.ts wrapper).
 * The hook returns a module-level constant so effects that depend on it
 * don't re-run on every render.
 */
const toastApi = {
  success: (msg: string) => toast.success(msg),
  error: (msg: string) => toast.error(msg),
  info: (msg: string) => toast.info(msg),
  achievement: (opts: { name: string; subtitle: string; icon?: string | null }) =>
    toast.custom(
      () => (
        <div className="flex w-full items-start gap-2.5">
          {opts.icon ? (
            <img
              src={imgUrl(opts.icon)}
              onError={imgUrlFallback}
              alt=""
              className="mt-0.5 h-9 w-9 flex-shrink-0 rounded-md object-cover ring-1 ring-black/40"
            />
          ) : (
            <Trophy size={16} className="mt-0.5 flex-shrink-0 text-warn" />
          )}
          <span className="min-w-0 flex-1">
            <div className="text-[10px] font-semibold uppercase tracking-wide text-warn">
              Achievement Unlocked
            </div>
            <div className="text-sm text-slate-200">{opts.name}</div>
            {opts.subtitle && <div className="text-xs text-faint">{opts.subtitle}</div>}
          </span>
        </div>
      ),
      { duration: 7000 },
    ),
};

export function useToast() {
  return toastApi;
}

/** Mount once at the root (main.tsx). sonner's Toaster region is aria-live polite. */
export function ToastProvider({ children }: { children: React.ReactNode }) {
  return (
    <>
      {children}
      <Toaster theme="dark" position="bottom-center" closeButton />
    </>
  );
}
