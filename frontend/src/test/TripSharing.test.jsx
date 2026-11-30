import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api, ApiError } from '../api/client';
import TripSharing from '../components/TripSharing';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal();

  return {
    ...actual,
    api: {
      get: vi.fn(),
      post: vi.fn(),
      delete: vi.fn(),
    },
  };
});

const TOKEN = 'a'.repeat(43);
const PATH = '/trips/7/share';
const SHARE_URL = `${window.location.origin}/shared/${TOKEN}`;

beforeEach(() => {
  Object.values(api).forEach((fn) => fn.mockReset());

  api.get.mockResolvedValue({
    enabled: false,
    token: null,
  });
});

describe('Trip sharing (A17)', () => {
  it('shows sharing disabled by default', async () => {
    render(<TripSharing tripId={7} />);

    expect(
      await screen.findByRole('button', { name: 'Share Trip' }),
    ).toBeInTheDocument();

    expect(api.get).toHaveBeenCalledWith(PATH);
    expect(screen.queryByLabelText('Your sharing link')).not.toBeInTheDocument();
  });

  it('creates a sharing link', async () => {
    api.post.mockResolvedValue({
      enabled: true,
      token: TOKEN,
    });

    render(<TripSharing tripId={7} />);

    await userEvent.click(
      await screen.findByRole('button', { name: 'Share Trip' }),
    );

    expect(api.post).toHaveBeenCalledWith(PATH);

    expect(
      await screen.findByLabelText('Your sharing link'),
    ).toHaveValue(SHARE_URL);

    expect(screen.getByText('Sharing link created.')).toBeInTheDocument();
  });

  it('loads an existing sharing link', async () => {
    api.get.mockResolvedValue({
      enabled: true,
      token: TOKEN,
    });

    render(<TripSharing tripId={7} />);

    const input = await screen.findByLabelText('Your sharing link');

    expect(input).toHaveValue(SHARE_URL);
    expect(input).toHaveAttribute('readonly');
    expect(api.post).not.toHaveBeenCalled();
  });

  it('copies the sharing link to the clipboard', async () => {
    const user = userEvent.setup();

    api.get.mockResolvedValue({
      enabled: true,
      token: TOKEN,
    });

    render(<TripSharing tripId={7} />);

    await user.click(
      await screen.findByRole('button', { name: 'Copy Link' }),
    );

    expect(
      await screen.findByText('Link copied to clipboard!'),
    ).toBeInTheDocument();

    expect(await navigator.clipboard.readText()).toBe(SHARE_URL);
  });

  it('disables sharing and removes the old link', async () => {
    api.get.mockResolvedValue({
      enabled: true,
      token: TOKEN,
    });

    api.delete.mockResolvedValue(null);

    render(<TripSharing tripId={7} />);

    await userEvent.click(
      await screen.findByRole('button', { name: 'Disable Sharing' }),
    );

    expect(api.delete).toHaveBeenCalledWith(PATH);

    expect(
      await screen.findByRole('button', { name: 'Share Trip' }),
    ).toBeInTheDocument();

    expect(screen.queryByLabelText('Your sharing link')).not.toBeInTheDocument();
  });

  it('shows an error when sharing settings cannot load', async () => {
    api.get.mockRejectedValue(
      new ApiError('Could not load sharing settings.', 500),
    );

    render(<TripSharing tripId={7} />);

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Could not load sharing settings.',
    );
  });

  it('shows an error when creating a link fails', async () => {
    api.post.mockRejectedValue(
      new ApiError('Could not enable sharing.', 500),
    );

    render(<TripSharing tripId={7} />);

    await userEvent.click(
      await screen.findByRole('button', { name: 'Share Trip' }),
    );

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Could not enable sharing.',
    );
  });

  it('keeps the existing link when disabling fails', async () => {
    api.get.mockResolvedValue({
      enabled: true,
      token: TOKEN,
    });

    api.delete.mockRejectedValue(
      new ApiError('Could not disable sharing.', 500),
    );

    render(<TripSharing tripId={7} />);

    await userEvent.click(
      await screen.findByRole('button', { name: 'Disable Sharing' }),
    );

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Could not disable sharing.',
    );

    await waitFor(() => {
      expect(
        screen.getByLabelText('Your sharing link'),
      ).toHaveValue(SHARE_URL);
    });
  });
});