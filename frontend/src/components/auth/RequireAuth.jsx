import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';

// Screens behind this need a signed-in driver; otherwise the login page opens and returns here afterwards.
export default function RequireAuth({ children }) {
  const { signedIn, wasSignedOutByUser } = useAuth();
  const location = useLocation();
  if (!signedIn) {
    // After Sign out the next driver starts at the start page; after an expired session, return to the same page.
    const state = wasSignedOutByUser() ? undefined : { from: location.pathname + location.search };
    return <Navigate to="/login" replace state={state} />;
  }
  return children;
}
