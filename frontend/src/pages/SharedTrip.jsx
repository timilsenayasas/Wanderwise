import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { api } from '../api/client';
import Card from '../components/Card';
import Spinner from '../components/Spinner';
import { formatDateRange } from '../lib/format';
import './SharedTrip.css';

export default function SharedTrip() {
  const { token } = useParams();
  const [trip, setTrip] = useState(null);
  const [status, setStatus] = useState('loading');

  useEffect(() => {
    let cancelled = false;

    setTrip(null);
    setStatus('loading');

    api.get(`/shared/${encodeURIComponent(token)}`, {
      credentials: 'omit',
      cache: 'no-store',
    })
      .then((data) => {
        if (!cancelled) {
          setTrip(data);
          setStatus('ready');
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setStatus(err.status === 404 ? 'notfound' : 'error');
        }
      });

    return () => {
      cancelled = true;
    };
  }, [token]);

  if (status === 'loading') {
    return (
      <main className="page container shared-trip">
        <Spinner size="lg" label="Loading shared itinerary" />
      </main>
    );
  }

  if (status !== 'ready') {
    return (
      <main className="page container shared-trip">
        <Card padding="lg">
          <h1>
            {status === 'notfound'
              ? 'Sharing link unavailable'
              : 'Could not load itinerary'}
          </h1>

          <p role="alert">
            {status === 'notfound'
              ? 'This sharing link is invalid or has been disabled by the trip owner.'
              : 'Something went wrong. Please refresh and try again.'}
          </p>
        </Card>
      </main>
    );
  }

  function formatCost(amount) {
    return `${trip.currency} ${Number(amount).toFixed(2)}`;
  }

  return (
    <main className="page container shared-trip">
      <header className="shared-trip__header">
        <span className="eyebrow">WanderWise</span>

        <span className="shared-trip__badge">
          Shared itinerary · Read-only
        </span>

        <h1>Trip to {trip.destination}</h1>

        <p>{trip.origin} → {trip.destination}</p>

        <dl className="shared-trip__facts">
          <div>
            <dt>Travel dates</dt>
            <dd>
              {formatDateRange(trip.start_date, trip.end_date)}
            </dd>
          </div>

          <div>
            <dt>Travelers</dt>
            <dd>{trip.travelers}</dd>
          </div>

          <div>
            <dt>Estimated itinerary cost</dt>
            <dd>{formatCost(trip.total_estimated_cost)}</dd>
          </div>
        </dl>

        <p className="text-muted">
          This itinerary was shared by its owner.
          Costs are estimates, not confirmed prices.
        </p>
      </header>

      <section className="shared-trip__days">
        <h2>Day-by-day itinerary</h2>

        {trip.days.map((day) => (
          <Card key={day.day_number} padding="lg">
            <h3>Day {day.day_number} — {day.date}</h3>

            {day.base_city && (
              <p className="text-muted">
                Base city: {day.base_city}
              </p>
            )}

            {day.in_transit && (
              <p className="text-muted">
                Overnight travel
              </p>
            )}

            <div className="shared-trip__activities">
              {day.activities.map((activity, index) => (
                <article
                  className="shared-trip__activity"
                  key={index}
                >
                  <div className="shared-trip__activity-top">
                    <span>{activity.start_time}</span>
                    <span>{activity.category}</span>
                  </div>

                  <h4>{activity.name}</h4>

                  <p className="text-muted">
                    {activity.location}
                  </p>

                  <p>{activity.description}</p>

                  <div className="shared-trip__activity-details">
                    <span>
                      {activity.duration_minutes} min
                    </span>

                    <strong>
                      {formatCost(activity.estimated_cost)}
                    </strong>
                  </div>

                  {activity.travel_time_to_next_minutes > 0 && (
                    <p className="text-muted">
                      Travel to next stop:
                      {' '}
                      {activity.travel_time_to_next_minutes} min
                    </p>
                  )}
                </article>
              ))}
            </div>
          </Card>
        ))}
      </section>

      <footer className="shared-trip__footer">
        Planned with WanderWise
      </footer>
    </main>
  );
}