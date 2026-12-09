import avatarNeutral from '../../assets/illustrations/avatar-neutral.svg';
import { useAuth } from '../../context/AuthContext';

// The signed-in driver's avatar photo, or the neutral illustration when none is uploaded.
export default function DriverAvatar({ className = 'w-8 h-8', src }) {
  const { avatarUrl, displayName } = useAuth();
  const url = src ?? avatarUrl;
  return (
    <img
      alt={url ? `${displayName}'s avatar` : 'Avatar (neutral illustration)'}
      className={`${className} rounded-full object-cover bg-surface-container-high`}
      src={url || avatarNeutral}
    />
  );
}
