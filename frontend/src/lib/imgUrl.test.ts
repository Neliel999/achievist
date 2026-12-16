import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { directUrl, imgUrl, imgUrlFallback, useProxiedBgUrl } from "./imgUrl";

describe("imgUrl", () => {
  it("rewrites known CDN hosts to the same-origin proxy", () => {
    const u = "https://cdn2.steamgriddb.com/grid/abc.png";
    expect(imgUrl(u)).toBe(`/api/img?url=${encodeURIComponent(u)}`);
  });

  it("rewrites subdomains of allowlisted suffixes", () => {
    const u = "https://avatars.steamstatic.com/abc.jpg";
    expect(imgUrl(u)).toBe(`/api/img?url=${encodeURIComponent(u)}`);
  });

  it("matches hosts case-insensitively", () => {
    const u = "https://CDN2.SteamGridDB.com/x.png";
    expect(imgUrl(u)).toBe(`/api/img?url=${encodeURIComponent(u)}`);
  });

  it("rewrites PSN payload image hosts (trophy icons stored by the psn sync)", () => {
    // m.np.playstation.com only serves JSON; these CDNs carry the images.
    for (const u of [
      "https://image.api.playstation.com/trophy/MjE0Ng==/abc.png",
      "https://psnobj.prod.dl.playstation.net/psnobj/MjE0Ng==/trophy.png",
      "https://nsx.np.dl.playstation.net/nsx/nsx/MjE0Ng==/trophy.png",
      "https://trophy01.np.community.playstation.net/trophy/np/MjE0Ng==/x.png",
    ]) {
      expect(imgUrl(u)).toBe(`/api/img?url=${encodeURIComponent(u)}`);
    }
  });

  it("leaves PSN lookalike hosts direct", () => {
    for (const u of [
      "https://evil-image.api.playstation.com/x.png",
      "https://notplaystation.net/x.png",
      "https://image.api.playstation.com.evil.com/x.png",
    ]) {
      expect(imgUrl(u)).toBe(u);
    }
  });

  it("rewrites Xbox/Epic/GOG payload image hosts stored by sync (issue #88)", () => {
    for (const u of [
      // Xbox titlehub images/displayImage + achievement mediaAssets (EDS CDN)
      "https://images-eds-ssl.xboxlive.com/image?url=abc123",
      "http://images-eds.xboxlive.com/image?url=abc123",
      // Epic keyImages + achievement unlocked/lockedIconLink
      "https://cdn1.epicgames.com/spt-assets/abc/cat.jpg",
      "https://cdn2.epicgames.com/epic/offer/abc.jpg",
      // GOG boxart/background from gogdb.org product.json
      "https://images.gog-statics.com/abc123.jpg",
    ]) {
      expect(imgUrl(u)).toBe(`/api/img?url=${encodeURIComponent(u)}`);
    }
  });

  it("leaves Xbox/Epic/GOG lookalike hosts direct", () => {
    for (const u of [
      "https://evil-images-eds-ssl.xboxlive.com/image?url=x",
      "https://images-eds-ssl.xboxlive.com.evil.com/x.png",
      "https://cdn1.epicgames.com.evil.com/x.png",
      "https://images.gog-statics.com.evil.com/x.jpg",
    ]) {
      expect(imgUrl(u)).toBe(u);
    }
  });

  it("passes unknown absolute hosts through unchanged (direct fetch)", () => {
    expect(imgUrl("https://nextcloud.example.com/s/x.png")).toBe(
      "https://nextcloud.example.com/s/x.png",
    );
    expect(imgUrl("https://steamstatic.com.evil.com/x.png")).toBe(
      "https://steamstatic.com.evil.com/x.png",
    );
  });

  it("passes relative paths and non-http schemes through unchanged", () => {
    expect(imgUrl("/static/icon.png")).toBe("/static/icon.png");
    expect(imgUrl("data:image/png;base64,AAAA")).toBe("data:image/png;base64,AAAA");
  });

  it("is null for missing input", () => {
    expect(imgUrl(null)).toBeNull();
    expect(imgUrl(undefined)).toBeNull();
    expect(imgUrl("")).toBeNull();
  });
});

describe("directUrl", () => {
  it("inverts imgUrl for proxied URLs", () => {
    const u = "https://cdn2.steamgriddb.com/hero/624f.png";
    expect(directUrl(imgUrl(u)!)).toBe(u);
  });

  it("leaves direct and relative URLs unchanged", () => {
    expect(directUrl("https://nextcloud.example.com/x.png")).toBe("https://nextcloud.example.com/x.png");
    expect(directUrl("/static/icon.png")).toBe("/static/icon.png");
  });

  it("survives a malformed encoded param", () => {
    expect(directUrl("/api/img?url=%E0%A4%A")).toBe("/api/img?url=%E0%A4%A");
  });
});

describe("imgUrlFallback", () => {
  // Emulates the DOM contract the handler relies on: getAttribute("src")
  // reflects the current src, and .src is assignable.
  function fakeImg(src: string): HTMLImageElement {
    const img = {
      src,
      getAttribute(name: string) {
        return name === "src" ? img.src : null;
      },
    };
    return img as unknown as HTMLImageElement;
  }
  const fire = (img: HTMLImageElement) => imgUrlFallback({ currentTarget: img } as never);

  it("swaps a proxied src for the direct URL", () => {
    const u = "https://cdn2.steamgriddb.com/hero/624f.png";
    const img = fakeImg(`/api/img?url=${encodeURIComponent(u)}`);
    fire(img);
    expect(img.src).toBe(u);
  });

  it("ignores non-proxied srcs and repeat failures (no loop)", () => {
    const img = fakeImg("https://nextcloud.example.com/x.png");
    fire(img);
    expect(img.src).toBe("https://nextcloud.example.com/x.png");
    // after a swap the attribute IS the direct URL, so a second error is a no-op
    const proxied = fakeImg(`/api/img?url=${encodeURIComponent("https://cdn2.steamgriddb.com/h.png")}`);
    fire(proxied);
    fire(proxied);
    expect(proxied.src).toBe("https://cdn2.steamgriddb.com/h.png");
  });
});

describe("useProxiedBgUrl", () => {
  class ProbeImage {
    static instances: ProbeImage[] = [];
    onload: (() => void) | null = null;
    onerror: (() => void) | null = null;
    src = "";
    constructor() {
      ProbeImage.instances.push(this);
    }
  }

  afterEach(() => {
    vi.unstubAllGlobals();
    ProbeImage.instances = [];
  });

  it("keeps the proxied URL when the probe loads", () => {
    vi.stubGlobal("Image", ProbeImage);
    const u = "https://cdn2.steamgriddb.com/hero/624f.png";
    const proxied = `/api/img?url=${encodeURIComponent(u)}`;
    const { result } = renderHook(() => useProxiedBgUrl(u));
    expect(result.current).toBe(proxied);
    act(() => ProbeImage.instances[0].onload?.());
    expect(result.current).toBe(proxied);
  });

  it("falls back to the direct URL when the proxy probe errors", () => {
    vi.stubGlobal("Image", ProbeImage);
    const u = "https://cdn2.steamgriddb.com/hero/624f.png";
    const { result } = renderHook(() => useProxiedBgUrl(u));
    act(() => ProbeImage.instances[0].onerror?.());
    expect(result.current).toBe(u);
  });

  it("passes non-proxied URLs through without probing, and null through as null", () => {
    vi.stubGlobal("Image", ProbeImage);
    const direct = "https://nextcloud.example.com/x.png";
    const { result } = renderHook(() => useProxiedBgUrl(direct));
    expect(result.current).toBe(direct);
    expect(ProbeImage.instances).toHaveLength(0);
    expect(renderHook(() => useProxiedBgUrl(null)).result.current).toBeNull();
  });
});
