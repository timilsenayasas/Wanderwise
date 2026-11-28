
import { render, screen, fireEvent } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../api/client';
import DestinationPhoto from '../components/DestinationPhoto';

vi.mock('../api/client', () => ({
    api: {
        get: vi.fn(),
    },
}));

const PHOTO = {
    photo_url: 'https://example.com/kathmandu.jpg',
    photographer: 'Test Photographer',
    photographer_url: 'https://www.pexels.com/',
};

beforeEach(() => {
    api.get.mockReset();
});

describe('DestinationPhoto - B4', () => {
    it('displays a destination photo with alt text', async () => {
        api.get.mockResolvedValue(PHOTO);

        render(<DestinationPhoto destination="Kathmandu" />);

        const image = await screen.findByRole('img', {
            name: 'Travel destination: Kathmandu',
        });

        expect(image).toHaveAttribute('src', PHOTO.photo_url);
        expect(api.get).toHaveBeenCalledWith('/photos?query=Kathmandu');
    });

    it('credits the photographer and Pexels', async () => {
        api.get.mockResolvedValue(PHOTO);

        render(<DestinationPhoto destination="Kathmandu" />);

        expect(
            await screen.findByText('Photo by Test Photographer on Pexels')
        ).toBeInTheDocument();
    });

    it('shows a fallback when no photo is available', async () => {
        api.get.mockResolvedValue(null);

        const { container } = render(
            <DestinationPhoto destination="Kathmandu" />
        );

        expect(await screen.findByText('Kathmandu')).toBeInTheDocument();
        expect(
            container.querySelector('.destination-photo__fallback')
        ).toBeInTheDocument();
        expect(screen.queryByRole('img')).not.toBeInTheDocument();
    });

    it('shows a fallback when the API request fails', async () => {
        api.get.mockRejectedValue(new Error('Network error'));

        render(<DestinationPhoto destination="Kathmandu" />);

        expect(await screen.findByText('Kathmandu')).toBeInTheDocument();
        expect(screen.queryByRole('img')).not.toBeInTheDocument();
    });

    it('shows a fallback when the image fails to load', async () => {
        api.get.mockResolvedValue(PHOTO);

        render(<DestinationPhoto destination="Kathmandu" />);

        const image = await screen.findByRole('img');
        fireEvent.error(image);

        expect(screen.getByText('Kathmandu')).toBeInTheDocument();
        expect(screen.queryByRole('img')).not.toBeInTheDocument();
    });

    it('supports the banner layout', async () => {
        api.get.mockResolvedValue(PHOTO);

        const { container } = render(
            <DestinationPhoto
                destination="Kathmandu"
                variant="banner"
            />
        );

        expect(await screen.findByRole('img')).toBeInTheDocument();
        expect(
            container.querySelector('.destination-photo--banner')
        ).toBeInTheDocument();
    });
});
