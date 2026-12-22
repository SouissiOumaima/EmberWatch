// Avatar of an account: its profile photo when it has one, its initials otherwise.
import { useEffect, useState } from 'react';
import { getPhotoUrl } from '../api/client.js';
import { initials } from '../utils/accounts.js';

export default function Avatar({ user, size = 'md' }) {
  const [url, setUrl] = useState(null);
  const username = user?.username;
  const hasPhoto = Boolean(user?.has_photo);
  const version = user?.photo_version ?? '';
  useEffect(() => {
    let alive = true;
    setUrl(null);
    if (username && hasPhoto) getPhotoUrl(username, version).then((u) => alive && setUrl(u));
    return () => {
      alive = false;
    };
  }, [username, hasPhoto, version]);
  const cls = `avatar${size === 'lg' ? ' avatar-lg' : size === 'xl' ? ' avatar-xl' : ''}`;
  return (
    <span className={cls} aria-hidden="true">
      {url ? <img src={url} alt="" /> : initials(user?.name)}
    </span>
  );
}
