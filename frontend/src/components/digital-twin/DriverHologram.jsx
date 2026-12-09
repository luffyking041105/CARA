import { Link } from 'react-router-dom';
import driverHologram from '../../assets/illustrations/driver-hologram.svg';
import { useAuth } from '../../context/AuthContext';

// The driver's portrait in the Driver Twin. With a profile photo it shows that photo (the hologram graphic becomes a
// dimmed backdrop); without one it shows the illustration and a link to add a photo. The photo is only an
// identity picture: CARA never analyses it (no face or emotion recognition).
export default function DriverHologram({ data, live = false }) {
  const { avatarUrl, displayName } = useAuth();
  return (
    <div className="lg:col-span-12 lg:order-first min-[1400px]:col-span-6 min-[1400px]:order-none bg-surface-container-low rounded-2xl p-space-md relative overflow-hidden shadow-2xl flex flex-col items-center justify-center border border-primary-container/30 group">
      <div className="absolute -inset-1 rounded-2xl bg-gradient-to-b from-primary-container/20 via-transparent to-primary/10 blur-xl pointer-events-none"></div>
      <div className="relative w-full h-80 md:h-96 rounded-xl overflow-hidden shadow-[0_0_32px_rgba(0,212,255,0.25)] flex items-center justify-center bg-surface-container-lowest">
        <img
          alt={avatarUrl ? '' : 'Illustrative driver avatar'}
          aria-hidden={avatarUrl ? 'true' : undefined}
          className={`w-full h-full object-cover object-center transform transition-transform duration-700 group-hover:scale-105 ${avatarUrl ? 'opacity-30 blur-[1px]' : ''}`}
          src={driverHologram}
        />
        {avatarUrl && (
          <div className="absolute inset-0 flex items-center justify-center pb-12">
            <div className="relative">
              <div className="absolute -inset-3 rounded-full border border-primary-container/40 animate-pulse" aria-hidden="true"></div>
              <div className="absolute -inset-6 rounded-full border border-primary-container/15" aria-hidden="true"></div>
              <img
                alt={`${displayName}'s profile photo`}
                className="relative w-40 h-40 md:w-48 md:h-48 rounded-full object-cover ring-2 ring-primary-container shadow-[0_0_40px_rgba(0,212,255,0.45)]"
                src={avatarUrl}
              />
            </div>
          </div>
        )}
        <div className="absolute inset-0 bg-gradient-to-t from-surface-container-lowest via-transparent to-transparent opacity-80 pointer-events-none"></div>
        <div className="absolute top-3 left-3 flex items-center gap-2 px-3 py-1 rounded-full bg-surface-container-lowest/80 backdrop-blur-md border border-primary-container/30">
          <span className="w-2 h-2 rounded-full bg-tertiary animate-pulse"></span>
          <span className="text-xs uppercase tracking-wider text-primary font-semibold">{avatarUrl ? 'Profile photo' : 'Illustrative avatar'}</span>
        </div>
        {/* Below sm and in the narrow 3-column range (lg..xl) the two top pills would overlap, so the second one drops below the first. */}
        {avatarUrl ? (
          <div className="absolute top-3 right-3 max-sm:top-12 max-sm:left-3 max-sm:right-auto px-2.5 py-1 rounded-full bg-surface-container-high/80 backdrop-blur-md text-on-surface-variant text-xs">
            Not analysed: no face or emotion recognition
          </div>
        ) : (
          <Link
            to="/profile"
            className="absolute top-3 right-3 max-sm:top-12 max-sm:left-3 max-sm:right-auto px-2.5 py-1 rounded-full bg-primary-container text-on-primary-container text-xs font-semibold flex items-center gap-1 hover:brightness-110"
          >
            <span className="material-symbols-outlined text-[14px]" aria-hidden="true">add_a_photo</span>
            Add your photo
          </Link>
        )}
        <div className="absolute bottom-3 inset-x-3 flex flex-wrap items-center justify-between gap-x-3 gap-y-1 px-space-md py-2.5 rounded-xl bg-surface-container-lowest/80 backdrop-blur-xl border border-outline-variant/30">
          <div className="flex flex-wrap items-center gap-2 min-w-0">
            <span className="text-base text-on-surface font-semibold truncate">{displayName}</span>
            <span className={`px-2 py-0.5 rounded text-xs uppercase font-semibold ${data.badgeClass}`}>
              {data.badge}
            </span>
          </div>
          <span className="text-xs text-on-surface-variant">{live ? 'Backend scenario' : 'Simulated'}</span>
        </div>
      </div>
    </div>
  );
}
