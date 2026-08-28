"use client";

import { msalInstance, startInteractiveSignIn } from "@/lib/msal";

export function SignInButton() {
  return (
    <button
      type="button"
      onClick={() => void startInteractiveSignIn()}
      disabled={!msalInstance}
      className="signin-btn"
      style={{ background: "var(--dt-gradient-brand)" }}
    >
      <style>{SIGNIN_BTN_STYLES}</style>
      <span className="signin-btn-glyph" aria-hidden="true">
        <span /><span /><span /><span />
      </span>
      Sign in with Microsoft
    </button>
  );
}

const SIGNIN_BTN_STYLES = `
  .signin-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 0.65rem;
    width: 100%;
    max-width: 22rem;
    padding: 0.85rem 1.25rem;
    border-radius: var(--dt-radius-md);
    font-weight: var(--dt-font-semibold);
    font-size: var(--dt-text-base);
    color: #fff;
    box-shadow: 0 12px 26px -10px rgba(200, 30, 30, 0.55);
    transition: transform 160ms ease, box-shadow 160ms ease, filter 160ms ease;
  }
  .signin-btn:hover:not(:disabled) {
    transform: translateY(-1px);
    box-shadow: 0 16px 32px -10px rgba(200, 30, 30, 0.6);
    filter: brightness(1.03);
  }
  .signin-btn:active:not(:disabled) { transform: translateY(0); }
  .signin-btn:disabled { opacity: 0.4; }

  .signin-btn-glyph {
    display: grid;
    grid-template-columns: repeat(2, 0.5rem);
    grid-auto-rows: 0.5rem;
    gap: 2px;
    flex: none;
  }
  .signin-btn-glyph span { display: block; width: 100%; height: 100%; background: #fff; }

  @media (prefers-reduced-motion: reduce) {
    .signin-btn { transition: none; }
    .signin-btn:hover:not(:disabled) { transform: none; }
  }
`;
