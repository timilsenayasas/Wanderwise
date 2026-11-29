import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api, ApiError } from '../api/client';
import SharedTrip from '../pages/SharedTrip';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal();

  return {
    ...actual,
    api: {
      get: vi.fn(),
    },
  };
});

const TOKEN = 'a'.repeat(43);

const SHARED_TRIP = {
  origin: 'Dallas, TX',
  destination: 'Chicago, IL',
  start_date: '2026-12-10',
  end_date: '2026-12-11',
  travelers: 2,
  currency: 'USD',
  total_estimated_cost: 50,
  days: [
    {
      day_number: 1,
      date: '2026-12-10',
      base_city: 'Chicago, IL',
      in_transit: false,
      activities: [
        {
          start_time: '09:00',
          duration_minutes: 120,
          name: 'Art Institute of Chicago',
          category: 'sightseeing',
          location: '111 S Michigan Ave',
          description: 'Explore the art museum.',
          estimated_cost: 50,
          travel_time_to_next_minutes: 0,
          latitude: null,
          longitude: null,
        },
      ],
    },
  ],
};

function renderSharedTrip(token = TOKEN) {
  render(
    <MemoryRouter initialEntries={[`/shared/${token}`]}>
      <Routes>
        <Route
          path="/shared/:token"
          element={<SharedTrip />}
        />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  api.get.mockReset();
});

describe('Public shared itinerary (A17)', () => {
  it('loads the shared itinerary without authentication cookies', async () => {
    api.get.mockResolvedValue(SHARED_TRIP);

    renderSharedTrip();

    expect(
      await screen.findByRole('heading', {
        name: 'Trip to Chicago, IL',
      }),
    ).toBeInTheDocument();

    expect(api.get).toHaveBeenCalledWith(
      `/shared/${TOKEN}`,
      {
        credentials: 'omit',
        cache: 'no-store',
      },
    );

    expect(api.get).toHaveBeenCalledTimes(1);
  });

  it('displays itinerary days and activity details', async () => {
    api.get.mockResolvedValue(SHARED_TRIP);

    renderSharedTrip();

    expect(
      await screen.findByText('Art Institute of Chicago'),
    ).toBeInTheDocument();

    expect(screen.getByText('Day 1 — 2026-12-10')).toBeInTheDocument();
    expect(screen.getByText('09:00')).toBeInTheDocument();
    expect(screen.getByText('120 min')).toBeInTheDocument();
    expect(screen.getByText('111 S Michigan Ave')).toBeInTheDocument();
    expect(screen.getByText('Explore the art museum.')).toBeInTheDocument();
    expect(screen.getAllByText('USD 50.00')).toHaveLength(2);
  });

  it('provides a read-only view without editing controls', async () => {
    api.get.mockResolvedValue(SHARED_TRIP);

    renderSharedTrip();

    expect(
      await screen.findByText(/shared itinerary · read-only/i),
    ).toBeInTheDocument();

    expect(screen.queryByRole('button')).not.toBeInTheDocument();
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(screen.queryByText('Edit Trip')).not.toBeInTheDocument();
    expect(screen.queryByText('Regenerate')).not.toBeInTheDocument();
    expect(screen.queryByText('Disable Sharing')).not.toBeInTheDocument();
  });

  it('shows an unavailable message for an invalid link', async () => {
    api.get.mockRejectedValue(
      new ApiError('Shared itinerary not found.', 404),
    );

    renderSharedTrip('invalid-token');

    expect(
      await screen.findByRole('heading', {
        name: 'Sharing link unavailable',
      }),
    ).toBeInTheDocument();

    expect(screen.getByRole('alert')).toHaveTextContent(
      /invalid or has been disabled/i,
    );
  });

  it('does not display itinerary data for a revoked link', async () => {
    api.get.mockRejectedValue(
      new ApiError('Shared itinerary not found.', 404),
    );

    renderSharedTrip();

    expect(
      await screen.findByRole('alert'),
    ).toHaveTextContent(/disabled/i);

    expect(
      screen.queryByText('Art Institute of Chicago'),
    ).not.toBeInTheDocument();
  });

  it('shows a helpful message when the server fails', async () => {
    api.get.mockRejectedValue(
      new ApiError('Server error.', 500),
    );

    renderSharedTrip();

    expect(
      await screen.findByRole('heading', {
        name: 'Could not load itinerary',
      }),
    ).toBeInTheDocument();

    expect(screen.getByRole('alert')).toHaveTextContent(
      /refresh and try again/i,
    );
  });
});