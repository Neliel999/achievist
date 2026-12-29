import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ApiError } from "../../api";
import type { ImportExophaseCatalogResponse } from "../../types";
import { useImportExophaseCatalog, useRefreshGuideLinks } from "./hooks";

export function useGameDetailActions(gameId: number) {
  const navigate = useNavigate();
  const location = useLocation();
  const queryClient = useQueryClient();
  const refreshGuides = useRefreshGuideLinks(gameId);
  const importCatalog = useImportExophaseCatalog(gameId);
  const [changingCover, setChangingCover] = useState(false);
  const [importingCatalog, setImportingCatalog] = useState(false);

  async function refreshGuideLinks() {
    try {
      await refreshGuides.mutateAsync();
    } catch {
      /* best-effort — leave whatever links were already there */
    }
  }

  async function importExophaseCatalog() {
    setImportingCatalog(true);
    try {
      // Failures arrive as a thrown ApiError carrying the server's `detail`
      // message, not as an `error` field on a 200 body. Only the 404
      // no-match case prompts for an alt title; anything else alerts below.
      let result: ImportExophaseCatalogResponse | Error | null = await importCatalog
        .mutateAsync(undefined)
        .catch((e: unknown) => e as Error);
      if (result instanceof ApiError && result.status === 404) {
        const altTitle = window.prompt(
          `${result.message}\n\nEnter the game's exact title as listed on exophase.com, or cancel to give up:`,
        );
        if (altTitle) {
          // A failed retry throws and lands in the outer catch below.
          result = await importCatalog.mutateAsync(altTitle);
        } else {
          result = null; // cancelled — give up quietly
        }
      }
      if (result instanceof Error) throw result;
      if (result) {
        window.alert(
          result.achievements_created
            ? `Imported ${result.achievements_created} achievement(s) from "${result.game_name}".`
            : `Found ${result.awards_found} achievement(s) on Exophase — all already synced, nothing new to add.`,
        );
      }
    } catch (e) {
      window.alert(e instanceof Error ? e.message : "Import failed.");
    } finally {
      setImportingCatalog(false);
    }
  }

  function goBack() {
    // Prefer real browser back (preserves scroll position / filters on the
    // page that linked here); fall back to the library if we were opened
    // directly (e.g. a bookmark or shared link — react-router gives the
    // initial entry a "default" key, meaning there's no in-app history).
    if (location.key !== "default") navigate(-1);
    else navigate("/");
  }

  function onCoverChanged() {
    void queryClient.invalidateQueries({ queryKey: ["game", gameId] });
  }

  return {
    goBack,
    refreshGuideLinks,
    refreshGuidesPending: refreshGuides.isPending,
    importExophaseCatalog,
    importingCatalog,
    changingCover,
    openChangingCover: () => setChangingCover(true),
    closeChangingCover: () => setChangingCover(false),
    onCoverChanged,
  };
}
