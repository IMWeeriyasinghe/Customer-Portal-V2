import { AuthGate } from "@/components/AuthGate";
import { LeaveView } from "@/components/LeaveView";

export default function LeavePage() {
  return (
    <div className="leave-page-shell">
      <div className="leave-page-orb leave-page-orb-one" aria-hidden="true" />
      <div className="leave-page-orb leave-page-orb-two" aria-hidden="true" />
      <div className="leave-page-grid" aria-hidden="true" />
      <AuthGate>
        <LeaveView />
      </AuthGate>
      <style>{`
        .leave-page-shell {
          position: relative;
          isolation: isolate;
          min-height: 100vh;
          overflow: hidden;
          background:
            radial-gradient(circle at 8% 0%, rgba(249, 115, 22, .095), transparent 30rem),
            radial-gradient(circle at 96% 12%, rgba(234, 179, 8, .08), transparent 27rem),
            linear-gradient(180deg, #fffdf9 0%, #fff 36%, #fffaf5 100%);
        }

        .leave-page-shell > :not(.leave-page-orb):not(.leave-page-grid):not(style) {
          position: relative;
          z-index: 2;
        }

        .leave-page-grid {
          position: absolute;
          inset: 0;
          z-index: -2;
          pointer-events: none;
          opacity: .24;
          background-image:
            linear-gradient(rgba(170, 94, 18, .055) 1px, transparent 1px),
            linear-gradient(90deg, rgba(170, 94, 18, .055) 1px, transparent 1px);
          background-size: 52px 52px;
          mask-image: linear-gradient(to bottom, #000, transparent 52%);
        }

        .leave-page-orb {
          position: absolute;
          z-index: -1;
          border-radius: 999px;
          pointer-events: none;
          filter: blur(2px);
          animation: leave-page-drift 18s ease-in-out infinite alternate;
        }

        .leave-page-orb-one {
          top: 8rem;
          right: -11rem;
          width: 29rem;
          height: 29rem;
          border: 1px solid rgba(249, 115, 22, .12);
          box-shadow: inset 0 0 7rem rgba(249, 115, 22, .045);
        }

        .leave-page-orb-two {
          top: 23rem;
          left: -9rem;
          width: 20rem;
          height: 20rem;
          border: 1px dashed rgba(234, 179, 8, .16);
          animation-duration: 24s;
          animation-direction: alternate-reverse;
        }

        @keyframes leave-page-drift {
          from { transform: rotate(0deg) translate3d(0, 0, 0); }
          to { transform: rotate(18deg) translate3d(0, 22px, 0); }
        }

        @media (prefers-reduced-motion: reduce) {
          .leave-page-orb { animation: none !important; }
        }
      `}</style>
    </div>
  );
}
