
import { render, screen, fireEvent } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../api/client';
import DestinationPhoto from '../components/DestinationPhoto';

vi.mock('../api/client', () => ({
    api: {
        get: vi.fn(),
    },
}));

const UTM = 'utm_source=wanderwise&utm_medium=referral';

const PHOTO = {
    photo_url: 'https://images.unsplash.com/photo-test?ixid=abc123&w=1080',
    photographer: 'Test Photographer',
    photographer_url: `https://unsplash.com/@testphotographer?${UTM}`,
};

const creditText = (_, element) =>
    element?.classList.contains('destination-photo__credit') &&
    element.textContent === 'Photo by Test Photographer on Unsplash';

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

    it('credits the photographer and Unsplash with links', async () => {
        api.get.mockResolvedValue(PHOTO);

        render(<DestinationPhoto destination="Kathmandu" />);

        expect(await screen.findByText(creditText)).toBeInTheDocument();

        const photographerLink = screen.getByRole('link', {
            name: 'Test Photographer',
        });
        const unsplashLink = screen.getByRole('link', { name: 'Unsplash' });

        expect(photographerLink).toHaveAttribute('href', PHOTO.photographer_url);
        expect(unsplashLink).toHaveAttribute(
            'href',
            `https://unsplash.com/?${UTM}`
        );

        for (const link of [photographerLink, unsplashLink]) {
            expect(link).toHaveAttribute('target', '_blank');
            expect(link).toHaveAttribute('rel', 'noopener noreferrer');
        }
    });

    it('shows the photographer as plain text when there is no profile link', async () => {
        api.get.mockResolvedValue({ ...PHOTO, photographer_url: null });

        render(<DestinationPhoto destination="Kathmandu" />);

        expect(await screen.findByText(creditText)).toBeInTheDocument();
        expect(
            screen.queryByRole('link', { name: 'Test Photographer' })
        ).not.toBeInTheDocument();
        expect(screen.getByRole('link', { name: 'Unsplash' })).toHaveAttribute(
            'href',
            `https://unsplash.com/?${UTM}`
        );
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
