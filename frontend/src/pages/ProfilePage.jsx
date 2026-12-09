import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import DriverAvatar from '../components/common/DriverAvatar';
import { ACCEPT_ATTR, checkFile, cropToDataUrl, loadImage } from '../utils/avatarImage';

const card = 'rounded-2xl bg-surface-container-low border border-surface-container-high/80 p-space-lg flex flex-col gap-space-md';
const input =
  'w-full rounded-xl bg-surface-container px-4 py-2.5 text-sm text-on-surface border border-surface-container-highest focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/30';
const btn = 'px-4 py-2 rounded-xl text-xs font-semibold flex items-center gap-1.5 disabled:opacity-50 disabled:cursor-not-allowed';
const primaryBtn = `${btn} bg-primary-container text-on-primary-container hover:brightness-110`;
const quietBtn = `${btn} bg-surface-container-high text-on-surface hover:bg-surface-bright`;

function Message({ msg }) {
  if (!msg) return null;
  return (
    <p role={msg.ok ? 'status' : 'alert'} className={`text-xs rounded-lg px-3 py-2 ${msg.ok ? 'bg-tertiary/10 text-tertiary' : 'bg-error-container/30 border border-error/40 text-on-surface'}`}>
      {msg.text}
    </p>
  );
}

// Picking a photo opens this editor: a live round preview, zoom and position sliders, then Save uploads a 256 x 256 JPEG.
function AvatarEditor({ file, onCancel, onSaved }) {
  const { uploadAvatar } = useAuth();
  const [img, setImg] = useState(null);
  const [crop, setCrop] = useState({ zoom: 1, offsetX: 0, offsetY: 0 });
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  useEffect(() => {
    let url;
    loadImage(file)
      .then((r) => {
        url = r.url;
        setImg(r.img);
      })
      .catch((e) => setMsg({ ok: false, text: e.message }));
    return () => url && URL.revokeObjectURL(url);
  }, [file]);

  useEffect(() => {
    if (img) setPreview(cropToDataUrl(img, crop));
  }, [img, crop]);

  const save = async () => {
    setBusy(true);
    setMsg(null);
    try {
      await uploadAvatar(cropToDataUrl(img, crop));
      onSaved();
    } catch (e) {
      setMsg({ ok: false, text: e.message });
      setBusy(false);
    }
  };

  const slider = (key, label, min, max, step) => (
    <label className="flex flex-col gap-1 text-xs text-on-surface-variant">
      <span>{label}</span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={crop[key]}
        onChange={(e) => setCrop((c) => ({ ...c, [key]: Number(e.target.value) }))}
        className="accent-[#00d4ff]"
      />
    </label>
  );

  return (
    <div className="rounded-xl bg-surface-container p-space-md flex flex-col sm:flex-row gap-space-lg items-center" aria-label="Adjust your photo">
      <div className="flex flex-col items-center gap-2">
        {preview ? <DriverAvatar className="w-32 h-32 ring-2 ring-primary" src={preview} /> : <div className="w-32 h-32 rounded-full bg-surface-container-high animate-pulse" />}
        <span className="text-[11px] text-on-surface-variant">Preview</span>
      </div>
      <div className="flex-1 w-full flex flex-col gap-space-sm">
        {slider('zoom', 'Zoom', 1, 3, 0.05)}
        {slider('offsetX', 'Left / right', -1, 1, 0.02)}
        {slider('offsetY', 'Up / down', -1, 1, 0.02)}
        <Message msg={msg} />
        <div className="flex flex-wrap gap-2 pt-1">
          <button type="button" className={primaryBtn} onClick={save} disabled={!img || busy}>
            <span className={`material-symbols-outlined text-[16px] ${busy ? 'animate-spin' : ''}`} aria-hidden="true">{busy ? 'progress_activity' : 'check'}</span>
            {busy ? 'Saving…' : 'Save photo'}
          </button>
          <button type="button" className={quietBtn} onClick={onCancel} disabled={busy}>Cancel</button>
        </div>
      </div>
    </div>
  );
}

// Change password: the current one is checked by the server first; the same rules as sign-up (8-72 characters).
function PasswordForm() {
  const { changePassword } = useAuth();
  const [f, setF] = useState({ current: '', next: '', repeat: '' });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const problem =
    f.next && f.next.length < 8 ? 'The new password needs at least 8 characters.'
      : f.next.length > 72 ? 'The new password can have at most 72 characters.'
        : f.repeat && f.next !== f.repeat ? 'The two new passwords do not match.'
          : f.next && f.next === f.current ? 'The new password is the same as the current one.'
            : null;
  const ready = f.current && f.next && f.repeat && !problem;
  const set = (k) => (e) => {
    setMsg(null);
    setF((x) => ({ ...x, [k]: e.target.value }));
  };

  const submit = async (e) => {
    e.preventDefault();
    if (!ready) return;
    setBusy(true);
    setMsg(null);
    try {
      await changePassword(f.current, f.next);
      setF({ current: '', next: '', repeat: '' });
      setMsg({ ok: true, text: 'Password changed. Use the new one next time you sign in.' });
    } catch (err) {
      setMsg({ ok: false, text: err.message.replace(/^API error \d+: /, '') });
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className={card} onSubmit={submit} aria-labelledby="password-h">
      <h2 id="password-h" className="text-base text-on-surface font-semibold">Change password</h2>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-space-md">
        <label className="flex flex-col gap-1.5">
          <span className="text-xs text-on-surface-variant font-medium">Current password</span>
          <input className={input} type="password" autoComplete="current-password" maxLength={128} value={f.current} onChange={set('current')} />
        </label>
        <label className="flex flex-col gap-1.5">
          <span className="text-xs text-on-surface-variant font-medium">New password</span>
          <input className={input} type="password" autoComplete="new-password" maxLength={72} value={f.next} onChange={set('next')} />
        </label>
        <label className="flex flex-col gap-1.5">
          <span className="text-xs text-on-surface-variant font-medium">Repeat new password</span>
          <input className={input} type="password" autoComplete="new-password" maxLength={72} value={f.repeat} onChange={set('repeat')} />
        </label>
      </div>
      {problem && <p className="text-xs text-on-surface-variant">{problem}</p>}
      <Message msg={msg} />
      <div>
        <button type="submit" className={primaryBtn} disabled={!ready || busy}>
          <span className="material-symbols-outlined text-[16px]" aria-hidden="true">key</span>
          {busy ? 'Changing…' : 'Change password'}
        </button>
      </div>
    </form>
  );
}

export default function ProfilePage() {
  const auth = useAuth();
  const { profile, profileError, updateProfile, removeAvatar, logout, avatarUrl, displayName, vehicleName, user } = auth;
  const navigate = useNavigate();
  const fileRef = useRef(null);
  const [file, setFile] = useState(null);
  const [dragOver, setDragOver] = useState(false);
  const [photoMsg, setPhotoMsg] = useState(null);
  const [form, setForm] = useState({ display_name: '', vehicle_name: '' });
  const [saving, setSaving] = useState(false);
  const [formMsg, setFormMsg] = useState(null);

  useEffect(() => {
    if (profile) setForm({ display_name: profile.display_name ?? '', vehicle_name: profile.vehicle_name ?? '' });
  }, [profile]);

  const pick = (f) => {
    const problem = checkFile(f);
    setPhotoMsg(problem ? { ok: false, text: problem } : null);
    if (!problem) setFile(f);
  };

  const saveDetails = async (e) => {
    e.preventDefault();
    setSaving(true);
    setFormMsg(null);
    try {
      await updateProfile({ display_name: form.display_name, vehicle_name: form.vehicle_name });
      setFormMsg({ ok: true, text: 'Saved.' });
    } catch (err) {
      setFormMsg({ ok: false, text: err.message });
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    setPhotoMsg(null);
    try {
      await removeAvatar();
      setPhotoMsg({ ok: true, text: 'Photo removed.' });
    } catch (e) {
      setPhotoMsg({ ok: false, text: e.message });
    }
  };

  const signOut = async () => {
    await logout();
    navigate('/login', { replace: true });
  };

  const dirty = profile && (form.display_name !== (profile.display_name ?? '') || form.vehicle_name !== (profile.vehicle_name ?? ''));

  return (
    <div className="flex flex-col w-full gap-space-xl max-w-4xl mx-auto pb-12">
      <section className="flex flex-col gap-2 pb-2 border-b border-surface-container-high/60">
        <div className="flex items-center gap-2 text-primary text-xs uppercase tracking-widest font-semibold">
          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">account_circle</span>
          <span>Driver profile</span>
        </div>
        <h1 className="text-3xl lg:text-4xl text-on-surface font-semibold tracking-tight">Profile</h1>
        <p className="text-on-surface-variant text-sm">Your photo, name and vehicle are shown in the top bar and the side menu, and saved to your account.</p>
      </section>

      {profileError && <Message msg={{ ok: false, text: `Could not load your profile: ${profileError}` }} />}

      <section className={card} aria-labelledby="photo-h">
        <h2 id="photo-h" className="text-base text-on-surface font-semibold">Avatar photo</h2>
        <div
          className={`flex flex-col sm:flex-row items-center gap-space-lg rounded-xl p-space-md border-2 border-dashed transition-colors ${dragOver ? 'border-primary bg-primary/5' : 'border-transparent'}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            pick(e.dataTransfer.files?.[0]);
          }}
        >
          <DriverAvatar className="w-28 h-28 ring-2 ring-surface-container-highest" />
          <div className="flex flex-col gap-2 items-center sm:items-start">
            <span className="text-lg text-on-surface font-semibold">{displayName}</span>
            <span className="text-xs text-on-surface-variant">{vehicleName}</span>
            <div className="flex flex-wrap gap-2 pt-1">
              <button type="button" className={primaryBtn} onClick={() => fileRef.current?.click()}>
                <span className="material-symbols-outlined text-[16px]" aria-hidden="true">upload</span>
                {avatarUrl ? 'Change photo' : 'Upload photo'}
              </button>
              {avatarUrl && (
                <button type="button" className={quietBtn} onClick={remove}>
                  <span className="material-symbols-outlined text-[16px]" aria-hidden="true">delete</span>
                  Remove photo
                </button>
              )}
            </div>
            <span className="text-[11px] text-on-surface-variant">JPEG, PNG, WebP, GIF or BMP, up to 15 MB. You can also drop a photo here. It is cropped to a square and shrunk to 256 × 256 before upload.</span>
          </div>
          <input
            ref={fileRef}
            type="file"
            accept={ACCEPT_ATTR}
            className="hidden"
            onChange={(e) => {
              pick(e.target.files?.[0]);
              e.target.value = '';
            }}
          />
        </div>
        {file && (
          <AvatarEditor
            key={`${file.name}-${file.lastModified}`}
            file={file}
            onCancel={() => setFile(null)}
            onSaved={() => {
              setFile(null);
              setPhotoMsg({ ok: true, text: 'Photo saved.' });
            }}
          />
        )}
        <Message msg={photoMsg} />
      </section>

      <form className={card} onSubmit={saveDetails} aria-labelledby="details-h">
        <h2 id="details-h" className="text-base text-on-surface font-semibold">Details</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-space-md">
          <label className="flex flex-col gap-1.5">
            <span className="text-xs text-on-surface-variant font-medium">Display name</span>
            <input className={input} maxLength={60} value={form.display_name} placeholder={user?.login_id ?? ''} onChange={(e) => setForm((f) => ({ ...f, display_name: e.target.value }))} />
          </label>
          <label className="flex flex-col gap-1.5">
            <span className="text-xs text-on-surface-variant font-medium">Vehicle name</span>
            <input className={input} maxLength={60} value={form.vehicle_name} placeholder="CARA Demo EV" onChange={(e) => setForm((f) => ({ ...f, vehicle_name: e.target.value }))} />
          </label>
        </div>
        <Message msg={formMsg} />
        <div>
          <button type="submit" className={primaryBtn} disabled={!dirty || saving}>
            {saving ? 'Saving…' : 'Save details'}
          </button>
        </div>
      </form>

      <PasswordForm />

      <section className={card} aria-labelledby="account-h">
        <h2 id="account-h" className="text-base text-on-surface font-semibold">Account</h2>
        <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
          <dt className="text-on-surface-variant">Login ID</dt>
          <dd className="text-on-surface font-mono">{user?.login_id}</dd>
          <dt className="text-on-surface-variant">Account created</dt>
          <dd className="text-on-surface">{profile?.account_created_at ? new Date(profile.account_created_at).toLocaleString() : '—'}</dd>
        </dl>
        <div className="flex flex-wrap gap-2">
          <Link to="/recommendations" className={quietBtn}>
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">history</span>My history
          </Link>
          <Link to="/insights" className={quietBtn}>
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">insights</span>Journey insights
          </Link>
          <Link to="/settings" className={quietBtn}>
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">settings</span>Settings
          </Link>
          <button type="button" className={`${btn} bg-error-container/40 text-on-surface hover:bg-error-container/60`} onClick={signOut}>
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">logout</span>Sign out
          </button>
        </div>
      </section>
    </div>
  );
}
