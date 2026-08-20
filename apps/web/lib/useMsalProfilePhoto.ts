"use client";

import { useEffect, useState } from "react";
import { msalInstance } from "./msal";

// Minimal, read-only scope - just enough to read the signed-in user's own
// profile photo, never anything broader (UAT §3: "must not request
// broader-than-needed Graph scopes"). Deliberately a SEPARATE scope
// request from the app's own API scope (lib/msal.ts's loginRequest) -
// this acquires a Graph-audience token, never mixed with the API token.
const GRAPH_PHOTO_SCOPES = ["User.Read"];
const GRAPH_PHOTO_URL = "https://graph.microsoft.com/v1.0/me/photo/$value";

// Caches the fetched photo Blob per signed-in account for the lifetime of
// this browser tab/session (module-level, survives component remounts
// across navigation) so re-mounting UserMenu never re-hits Graph for a
// photo it already has. Never persisted to sessionStorage/localStorage -
// an in-memory cache only, cleared on a full page reload/sign-out.
const photoCache = new Map<string, Promise<Blob | null>>();

async function fetchGraphPhoto(homeAccountId: string): Promise<Blob | null> {
  const cached = photoCache.get(homeAccountId);
  if (cached) return cached;

  const promise = (async () => {
    if (!msalInstance) return null;
    const account = msalInstance
      .getAllAccounts()
      .find((a) => a.homeAccountId === homeAccountId);
    if (!account) return null;

    try {
      const result = await msalInstance.acquireTokenSilent({ scopes: GRAPH_PHOTO_SCOPES, account });
      const response = await fetch(GRAPH_PHOTO_URL, {
        headers: { Authorization: `Bearer ${result.accessToken}` },
      });
      // A 404 (no photo configured) or a 403 (no permission granted) are
      // both ordinary, expected outcomes here - never surfaced as an
      // error, just an absent photo that falls back to initials.
      if (!response.ok) return null;
      return await response.blob();
    } catch {
      // Silent consent required, network failure, or any other Graph
      // error - the caller always has a safe initials fallback, so this
      // never throws or logs anything that could contain a token/claim.
      return null;
    }
  })();

  photoCache.set(homeAccountId, promise);
  return promise;
}

/**
 * The signed-in MSAL user's own Microsoft 365/Entra profile photo, as a
 * blob object URL - never the raw Graph URL (which would require an
 * Authorization header a plain <img src> can't send), and the access
 * token is never exposed in a URL/query param/log (UAT §3). Returns null
 * (initials fallback territory) while loading, on any failure, and for
 * every non-MSAL auth mode (dev identity selector has no Graph account
 * at all) - callers must always have a working initials fallback ready,
 * this hook never blocks rendering on the photo.
 *
 * Deliberately does NOT attempt to resolve a photo for anyone other than
 * the actual signed-in browser account - during an active Admin View-As
 * session the caller must pass photosEnabled=false (see UserMenu.tsx) so
 * the real admin's own photo is never shown next to the effective
 * viewed-as user's name, which would misleadingly imply the photo
 * belongs to that other person.
 */
export function useMsalProfilePhoto(enabled: boolean): string | null {
  const [objectUrl, setObjectUrl] = useState<string | null>(null);

  useEffect(() => {
    if (!enabled || !msalInstance) {
      setObjectUrl(null);
      return;
    }
    const account = msalInstance.getActiveAccount();
    if (!account) {
      setObjectUrl(null);
      return;
    }

    let cancelled = false;
    let createdUrl: string | null = null;

    fetchGraphPhoto(account.homeAccountId).then((blob) => {
      if (cancelled || !blob) return;
      createdUrl = URL.createObjectURL(blob);
      setObjectUrl(createdUrl);
    });

    return () => {
      cancelled = true;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [enabled]);

  return objectUrl;
}
