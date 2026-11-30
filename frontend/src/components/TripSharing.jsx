import { useEffect, useState } from 'react';
import { api } from '../api/client';
import Button from './Button';
import Card from './Card';
import './TripSharing.css';

export default function TripSharing({ tripId }) {
  const [share, setShare] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const path = `/trips/${tripId}/share`;

  useEffect(() => {
    let cancelled = false;

    setShare(null);
    setError('');
    setMessage('');

    api.get(path)
      .then((data) => {
        if (!cancelled) setShare(data);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err.message || 'Could not load sharing settings.');
        }
      });

    return () => {
      cancelled = true;
    };
  }, [path]);

  const shareUrl = share?.token
    ? `${window.location.origin}/shared/${share.token}`
    : '';

  async function enableSharing() {
    setBusy(true);
    setError('');
    setMessage('');

    try {
      setShare(await api.post(path));
      setMessage('Sharing link created.');
    } catch (err) {
      setError(err.message || 'Could not enable sharing.');
    } finally {
      setBusy(false);
    }
  }

  async function disableSharing() {
    setBusy(true);
    setError('');
    setMessage('');

    try {
      await api.delete(path);
      setShare({ enabled: false, token: null });
      setMessage('Sharing disabled. The old link no longer works.');
    } catch (err) {
      setError(err.message || 'Could not disable sharing.');
    } finally {
      setBusy(false);
    }
  }

  async function copyLink() {
    setError('');
    setMessage('');

    try {
      await navigator.clipboard.writeText(shareUrl);
      setMessage('Link copied to clipboard!');
    } catch {
      setMessage('Select the link below and copy it manually.');
    }
  }

  return (
    <Card padding="md" className="trip-sharing">
      <h2>Share your trip</h2>

      <p className="text-muted">
        Anyone with the link can view your itinerary,
        including travel dates and estimated activity costs,
        without logging in. They cannot edit your trip.
      </p>

      {error && (
        <p className="trip-page__alert" role="alert">
          {error}
        </p>
      )}

      {!share && !error && (
        <p role="status">Loading sharing settings...</p>
      )}

      {share && !share.enabled && (
        <div className="trip-sharing__actions">
          <Button
            variant="secondary"
            size="sm"
            onClick={enableSharing}
            loading={busy}
          >
            Share Trip
          </Button>
        </div>
      )}

      {share?.enabled && (
        <>
          <label htmlFor="trip-share-link">
            Your sharing link
          </label>

          <input
            id="trip-share-link"
            className="trip-sharing__link"
            value={shareUrl}
            readOnly
            onFocus={(event) => event.target.select()}
          />

          <div className="trip-sharing__actions">
            <Button
              variant="primary"
              size="sm"
              onClick={copyLink}
              disabled={busy}
            >
              Copy Link
            </Button>

            <Button
              variant="secondary"
              size="sm"
              onClick={disableSharing}
              loading={busy}
            >
              Disable Sharing
            </Button>
          </div>
        </>
      )}

      {message && (
        <p className="trip-sharing__message" role="status">
          {message}
        </p>
      )}
    </Card>
  );
}