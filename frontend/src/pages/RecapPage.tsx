import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../api";
import { Skeleton } from "../components/Skeleton";
import { RecapStory } from "../components/RecapStory";
import { useToast } from "../components/Toast";
import type { RecapResponse } from "../types";

export function RecapPage() {
  const { year } = useParams();
  const y = Number(year);
  const valid = Number.isInteger(y);
  const [recap, setRecap] = useState<RecapResponse | null>(null);
  const [error, setError] = useState(false);
  const toast = useToast();

  useEffect(() => {
    if (!valid) return;
    let cancelled = false;
    api
      .recap(y)
      .then((r) => {
        if (!cancelled) setRecap(r);
      })
      .catch(() => {
        if (!cancelled) setError(true);
      });
    return () => {
      cancelled = true;
    };
  }, [y, valid]);

  const refresh = useCallback(() => {
    if (!valid) return;
    api
      .refreshRecap(y)
      .then((r) => {
        setRecap(r);
        toast.success("Recap refreshed");
      })
      .catch(() => toast.error("Could not refresh the recap"));
  }, [y, valid, toast]);

  if (!valid) {
    return <div className="py-16 text-center text-muted">Invalid year.</div>;
  }
  if (error) {
    return <div className="py-16 text-center text-muted">Could not load the {y} recap.</div>;
  }
  if (!recap) {
    return (
      <div className="space-y-3 py-8">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-[60vh] w-full" />
      </div>
    );
  }
  return <RecapStory recap={recap} onRefresh={refresh} />;
}
