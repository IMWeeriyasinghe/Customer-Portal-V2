"use client";

import type { ReactNode } from "react";

/**
 * Marketing-flavoured sign-in screen (UI-only uplift — no auth behaviour
 * lives here). The real controls are passed in as slots:
 *   - `entra`  : the "Sign in with Microsoft" button (when Entra is configured)
 *   - `dev`    : the dev-only seeded-identity selector (dev deployments only)
 * so this component never decides which sign-in paths exist.
 *
 * Left column: the actual sign-in card. Right column: a purely decorative,
 * `aria-hidden` panel with a slow, self-limiting ambient animation so the
 * page feels alive without distracting. Every motion touch collapses under
 * `prefers-reduced-motion` (see the media block in SIGNIN_STYLES), matching
 * the dashboard's own approach.
 */
export function SignInScreen({
  entra,
  dev,
  showIntro,
}: {
  entra?: ReactNode;
  dev?: ReactNode;
  showIntro: boolean;
}) {
  return (
    <div className="signin-screen">
      <style>{SIGNIN_STYLES}</style>

      <div className="signin-grid">
        <section className="signin-card dt-rise-in" aria-labelledby="signin-heading">
          <span className="signin-badge" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d="M20 21a8 8 0 0 0-16 0" />
              <circle cx="12" cy="7" r="4" />
            </svg>
          </span>

          <h1 id="signin-heading" className="signin-heading">
            Welcome to
            <br />
            the Customer Portal
          </h1>

          {showIntro && (
            <p className="signin-sub">
              Sign in with your Dijital Team Microsoft account to continue.
            </p>
          )}

          {entra && <div className="signin-action">{entra}</div>}

          {entra && (
            <p className="signin-secure">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z" />
              </svg>
              Secure access powered by Microsoft Entra ID
            </p>
          )}

          {dev && <div className="signin-dev">{dev}</div>}
        </section>

        <div className="signin-aside" aria-hidden="true">
          <div className="signin-aside-inner">
            <div className="signin-orbit signin-orbit--a" />
            <div className="signin-orbit signin-orbit--b" />
            <div className="signin-orbit signin-orbit--c" />

            <div className="signin-spin">
              <span className="signin-node signin-node--1" />
              <span className="signin-node signin-node--2" />
              <span className="signin-node signin-node--3" />
            </div>

            <div className="signin-mock">
              <div className="signin-mock-side">
                <span className="signin-mock-logo" />
                <span className="signin-mock-ic" />
                <span className="signin-mock-ic" />
                <span className="signin-mock-ic" />
                <span className="signin-mock-ic" />
              </div>
              <div className="signin-mock-body">
                <span className="signin-mock-bar signin-mock-bar--wide" />
                <div className="signin-mock-row">
                  <div className="signin-mock-tile">
                    <svg className="signin-spark" viewBox="0 0 120 48" preserveAspectRatio="none" aria-hidden="true">
                      <path d="M2 40 L22 30 L42 34 L62 16 L82 22 L100 8 L118 12" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  </div>
                  <div className="signin-mock-tile signin-mock-tile--donut">
                    <span className="signin-donut" />
                  </div>
                </div>
                <span className="signin-mock-bar" />
                <span className="signin-mock-bar signin-mock-bar--short" />
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

const SIGNIN_STYLES = `
  .signin-screen {
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 2.5rem 1.25rem;
    min-height: clamp(30rem, calc(100dvh - 10rem), 52rem);
  }
  .signin-grid {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: 1.5rem;
    width: 100%;
    max-width: 62rem;
  }

  .signin-card {
    position: relative;
    align-self: center;
    background: var(--dt-surface-white);
    border: 1px solid var(--dt-border-base);
    border-radius: var(--dt-radius-xl);
    box-shadow: var(--dt-shadow-card);
    padding: 2.25rem 2rem;
  }
  .signin-badge {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 3rem;
    height: 3rem;
    border-radius: var(--dt-radius-md);
    color: var(--dt-brand-orange);
    background: var(--dt-avatar-bg);
    border: 1px solid var(--dt-avatar-border);
  }
  .signin-heading {
    margin: 1.15rem 0 0;
    font-size: clamp(1.7rem, 1.2rem + 1.6vw, 2.35rem);
    line-height: 1.14;
    font-weight: var(--dt-font-bold);
    letter-spacing: -0.01em;
    color: var(--dt-text-primary);
  }
  .signin-sub {
    margin: 0.9rem 0 0;
    max-width: 30rem;
    font-size: var(--dt-text-sm);
    line-height: 1.5;
    color: var(--dt-text-muted);
  }
  .signin-action { margin-top: 1.5rem; }
  .signin-secure {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin: 1rem 0 0;
    font-size: var(--dt-text-xs);
    color: var(--dt-text-muted);
  }
  .signin-secure svg { color: var(--dt-brand-orange); flex: none; }
  .signin-dev { margin-top: 1.75rem; }

  /* ---- Decorative panel (right) ------------------------------------ */
  .signin-aside { display: none; }

  @media (min-width: 920px) {
    .signin-grid { grid-template-columns: minmax(0, 27rem) minmax(0, 1fr); }
    .signin-aside {
      position: relative;
      display: block;
      overflow: hidden;
      border-radius: var(--dt-radius-xl);
      border: 1px solid var(--dt-border-base);
      background:
        radial-gradient(120% 80% at 88% 12%, rgba(249, 115, 22, 0.12), transparent 60%),
        radial-gradient(90% 70% at 6% 92%, rgba(200, 30, 30, 0.10), transparent 58%),
        linear-gradient(180deg, #fff, var(--dt-surface-50));
    }
  }
  .signin-aside-inner { position: absolute; inset: 0; }

  .signin-orbit {
    position: absolute;
    top: 50%;
    left: 50%;
    border: 1px solid rgba(249, 115, 22, 0.22);
    border-radius: 999px;
    transform: translate(-50%, -50%);
  }
  .signin-orbit--a { width: 30rem; height: 30rem; }
  .signin-orbit--b { width: 21rem; height: 21rem; border-color: rgba(200, 30, 30, 0.16); }
  .signin-orbit--c { width: 12.5rem; height: 12.5rem; border-style: dashed; border-color: rgba(148, 163, 184, 0.4); }

  .signin-spin {
    position: absolute;
    top: 50%;
    left: 50%;
    width: 30rem;
    height: 30rem;
    margin: -15rem 0 0 -15rem;
    animation: signin-spin 34s linear infinite;
  }
  .signin-node {
    position: absolute;
    width: 0.7rem;
    height: 0.7rem;
    border-radius: 999px;
    box-shadow: 0 4px 12px rgba(15, 23, 42, 0.12);
  }
  .signin-node--1 { top: 0; left: 50%; margin-left: -0.35rem; background: linear-gradient(135deg, #c81e1e, #f97316); }
  .signin-node--2 { top: 50%; left: 100%; margin: -0.35rem 0 0 -0.35rem; width: 0.55rem; height: 0.55rem; background: #f97316; }
  .signin-node--3 {
    top: 82%; left: 12%;
    width: 0.5rem; height: 0.5rem;
    background: #fff;
    border: 2px solid rgba(249, 115, 22, 0.7);
  }

  .signin-mock {
    position: absolute;
    top: 50%;
    left: 50%;
    width: 19rem;
    height: 12.5rem;
    transform: translate(-50%, -50%);
    display: grid;
    grid-template-columns: 3rem 1fr;
    overflow: hidden;
    border-radius: var(--dt-radius-lg);
    background: rgba(255, 255, 255, 0.92);
    border: 1px solid var(--dt-border-base);
    box-shadow: 0 24px 60px -20px rgba(88, 40, 14, 0.35);
    backdrop-filter: blur(2px);
    animation: signin-float 9s ease-in-out infinite;
  }
  .signin-mock-side {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 0.6rem;
    padding: 0.75rem 0;
    background: linear-gradient(180deg, rgba(249, 115, 22, 0.06), rgba(249, 115, 22, 0.02));
    border-right: 1px solid var(--dt-border-base);
  }
  .signin-mock-logo { width: 1rem; height: 1rem; border-radius: 0.3rem; background: linear-gradient(135deg, #c81e1e, #f97316); }
  .signin-mock-ic { width: 0.9rem; height: 0.9rem; border-radius: 0.25rem; background: var(--dt-border-medium); }
  .signin-mock-body { display: flex; flex-direction: column; gap: 0.55rem; padding: 0.85rem; }
  .signin-mock-bar { height: 0.5rem; border-radius: 999px; background: var(--dt-surface-100); }
  .signin-mock-bar--wide { width: 70%; background: var(--dt-border-medium); }
  .signin-mock-bar--short { width: 45%; }
  .signin-mock-row { display: grid; grid-template-columns: 1fr 1fr; gap: 0.55rem; margin: 0.15rem 0; }
  .signin-mock-tile {
    height: 3.4rem;
    border-radius: 0.6rem;
    border: 1px solid var(--dt-border-base);
    background: var(--dt-surface-50);
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 0.4rem;
  }
  .signin-spark {
    width: 100%;
    height: 100%;
    color: var(--dt-brand-orange);
    stroke-dasharray: 260;
    stroke-dashoffset: 260;
    animation: signin-draw 7s ease-in-out infinite;
  }
  .signin-mock-tile--donut { background: #fff; }
  .signin-donut {
    width: 2.4rem;
    height: 2.4rem;
    border-radius: 999px;
    background: conic-gradient(#f97316 0 62%, var(--dt-surface-100) 62% 100%);
    -webkit-mask: radial-gradient(farthest-side, transparent 58%, #000 60%);
            mask: radial-gradient(farthest-side, transparent 58%, #000 60%);
    animation: signin-spin 18s linear infinite;
  }

  @keyframes signin-spin { to { transform: rotate(360deg); } }
  @keyframes signin-float {
    0%, 100% { transform: translate(-50%, -50%); }
    50% { transform: translate(-50%, calc(-50% - 0.7rem)); }
  }
  @keyframes signin-draw {
    0% { stroke-dashoffset: 260; }
    45%, 70% { stroke-dashoffset: 0; }
    100% { stroke-dashoffset: 260; }
  }

  @media (prefers-reduced-motion: reduce) {
    .signin-spin, .signin-mock, .signin-spark, .signin-donut { animation: none !important; }
    .signin-spark { stroke-dashoffset: 0; }
  }
`;
