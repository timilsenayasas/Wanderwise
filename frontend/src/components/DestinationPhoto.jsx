
import { useEffect, useState } from 'react';
import { api } from '../api/client';
import './DestinationPhoto.css';

export default function DestinationPhoto({
    destination,
    variant = 'card',
}) {
    const [photo, setPhoto] = useState(null);
    const [imageFailed, setImageFailed] = useState(false);

    useEffect(() => {
        let cancelled = false;

        setPhoto(null);
        setImageFailed(false);

        async function loadPhoto() {
            if (!destination?.trim()) return;

            try {
                const data = await api.get(
                    `/photos?query=${encodeURIComponent(destination)}`
                );

                if (!cancelled) {
                    setPhoto(data ?? null);
                }
            } catch {
                if (!cancelled) {
                    setPhoto(null);
                }
            }
        }

        loadPhoto();

        return () => {
            cancelled = true;
        };
    }, [destination]);

    const hasPhoto = photo?.photo_url && !imageFailed;

    return (
        <div className={`destination-photo destination-photo--${variant}`}>
            {hasPhoto ? (
                <>
                    <img
                        src={photo.photo_url}
                        alt={`Travel destination: ${destination}`}
                        className="destination-photo__image"
                        loading={variant === 'banner' ? 'eager' : 'lazy'}
                        onError={() => setImageFailed(true)}
                    />

                    {photo.photographer && (
                        <span className="destination-photo__credit">
                            Photo by {photo.photographer} on Pexels
                        </span>
                    )}
                </>
            ) : (
                <div className="destination-photo__fallback">
                    <span>{destination || 'Your next adventure'}</span>
                </div>
            )}
        </div>
    );
}

