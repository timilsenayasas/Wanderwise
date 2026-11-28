
import { render, screen, fireEvent, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../api/client';
import WeatherTab from '../components/WeatherTab';

vi.mock('../api/client', () => ({
    api: {
        get: vi.fn(),
    },
}));

const UNIT_KEY = 'wanderwise-weather-unit';

function forecastDay(date, precipitationProbability, weatherCode = 1) {
    return {
        date,
        type: 'forecast',
        temperature_max: 20,
        temperature_min: 10,
        precipitation_probability: precipitationProbability,
        weather_code: weatherCode,
        unit: '°C',
        label: 'Daily forecast',
    };
}

function mockWeather(days) {
    api.get.mockResolvedValue({
        destination: 'Chicago, IL',
        days,
        attribution: 'Weather data by Open-Meteo.com',
    });
}

beforeEach(() => {
    api.get.mockReset();
    localStorage.removeItem(UNIT_KEY);
});

describe('Weather tab', () => {
    it('shows the chance of rain, or says it is not available', async () => {
        mockWeather([
            forecastDay('2026-10-30', 40),
            forecastDay('2026-10-31', null),
        ]);

        render(<WeatherTab trip={{ id: 7 }} />);

        const [first, second] = await screen.findAllByRole('article');

        expect(api.get).toHaveBeenCalledWith('/trips/7/weather');
        expect(first).toHaveTextContent('Chance of rain: 40%');
        expect(second).toHaveTextContent('Chance of rain: not available');
        expect(second).not.toHaveTextContent('%');
    });

    it('displays daily weather icons and condition labels', async () => {
        mockWeather([
            forecastDay('2026-10-30', 10, 0),
            forecastDay('2026-10-31', 80, 63),
        ]);

        render(<WeatherTab trip={{ id: 7 }} />);

        const [first, second] = await screen.findAllByRole('article');

        expect(first).toHaveTextContent('Clear sky');
        expect(second).toHaveTextContent('Rain');
        expect(first.querySelector('.weather-icon')).toHaveTextContent('☀️');
        expect(second.querySelector('.weather-icon')).toHaveTextContent('🌧️');
    });

    it('switches between Celsius and Fahrenheit', async () => {
        mockWeather([forecastDay('2026-10-30', 10)]);

        render(<WeatherTab trip={{ id: 7 }} />);

        expect(await screen.findByText('20°C')).toBeInTheDocument();
        expect(screen.getByText('10°C')).toBeInTheDocument();

        fireEvent.click(screen.getByRole('button', { name: 'Fahrenheit' }));

        expect(screen.getByText('68°F')).toBeInTheDocument();
        expect(screen.getByText('50°F')).toBeInTheDocument();

        fireEvent.click(screen.getByRole('button', { name: 'Celsius' }));

        expect(screen.getByText('20°C')).toBeInTheDocument();
        expect(screen.getByText('10°C')).toBeInTheDocument();
    });

    it('remembers the selected temperature unit after remounting', async () => {
        mockWeather([forecastDay('2026-10-30', 10)]);

        const { unmount } = render(<WeatherTab trip={{ id: 7 }} />);

        await screen.findByText('20°C');

        fireEvent.click(screen.getByRole('button', { name: 'Fahrenheit' }));

        expect(localStorage.getItem(UNIT_KEY)).toBe('F');

        unmount();

        render(<WeatherTab trip={{ id: 7 }} />);

        expect(await screen.findByText('68°F')).toBeInTheDocument();
        expect(
            screen.getByRole('button', { name: 'Fahrenheit' })
        ).toHaveAttribute('aria-pressed', 'true');
    });

    it('shows a rain warning on days with outdoor activities', async () => {
        mockWeather([forecastDay('2026-10-30', 80, 63)]);

        const itinerary = {
            days: [
                {
                    date: '2026-10-30',
                    activities: [
                        { name: 'Hiking in the park', category: 'nature' },
                    ],
                },
            ],
        };

        render(<WeatherTab trip={{ id: 7 }} itinerary={itinerary} />);

        expect(
            await screen.findByText(/Rain may affect outdoor activities/i)
        ).toBeInTheDocument();
    });

    it('does not show a rain warning for indoor activities', async () => {
        mockWeather([forecastDay('2026-10-30', 90, 63)]);

        const itinerary = {
            days: [
                {
                    date: '2026-10-30',
                    activities: [
                        { name: 'Visit the museum', category: 'sightseeing' },
                    ],
                },
            ],
        };

        render(<WeatherTab trip={{ id: 7 }} itinerary={itinerary} />);

        await screen.findByRole('article');

        expect(
            screen.queryByText(/Rain may affect outdoor activities/i)
        ).not.toBeInTheDocument();
    });

    it('does not warn about rain on dry days with outdoor activities', async () => {
        mockWeather([forecastDay('2026-10-30', 10, 0)]);

        const itinerary = {
            days: [
                {
                    date: '2026-10-30',
                    activities: [
                        { name: 'Walking tour', category: 'sightseeing' },
                    ],
                },
            ],
        };

        render(<WeatherTab trip={{ id: 7 }} itinerary={itinerary} />);

        await screen.findByRole('article');

        expect(
            screen.queryByText(/Rain may affect outdoor activities/i)
        ).not.toBeInTheDocument();
    });

    it('only warns on the matching itinerary date', async () => {
        mockWeather([
            forecastDay('2026-10-30', 80, 63),
            forecastDay('2026-10-31', 80, 63),
        ]);

        const itinerary = {
            days: [
                {
                    date: '2026-10-31',
                    activities: [
                        { name: 'Walking tour', category: 'sightseeing' },
                    ],
                },
            ],
        };

        render(<WeatherTab trip={{ id: 7 }} itinerary={itinerary} />);

        const [first, second] = await screen.findAllByRole('article');

        expect(
            within(first).queryByText(/Rain may affect outdoor activities/i)
        ).not.toBeInTheDocument();

        expect(
            within(second).getByText(/Rain may affect outdoor activities/i)
        ).toBeInTheDocument();
    });

    it('labels historical averages without showing forecast warnings', async () => {
        mockWeather([
            {
                date: '2027-06-01',
                type: 'seasonal_average',
                temperature_max: 25,
                temperature_min: 15,
                years_used: 3,
                label: 'Historical average (not a forecast)',
            },
        ]);

        render(
            <WeatherTab
                trip={{ id: 7 }}
                itinerary={{
                    days: [
                        {
                            date: '2027-06-01',
                            activities: [
                                { name: 'Hiking', category: 'nature' },
                            ],
                        },
                    ],
                }}
            />
        );

        expect(
            await screen.findByText('Based on 3 historical years. Not a forecast.')
        ).toBeInTheDocument();

        expect(screen.queryByText(/Chance of rain:/i)).not.toBeInTheDocument();
        expect(
            screen.queryByText(/Rain may affect outdoor activities/i)
        ).not.toBeInTheDocument();
    });

    it('handles unavailable weather data', async () => {
        mockWeather([
            {
                date: '2026-10-30',
                type: 'unavailable',
                label: 'Weather information unavailable',
            },
        ]);

        render(<WeatherTab trip={{ id: 7 }} />);

        expect(
            await screen.findByText('Weather data is unavailable for this date.')
        ).toBeInTheDocument();
    });

    it('handles missing temperatures without displaying invalid values', async () => {
        mockWeather([
            {
                ...forecastDay('2026-10-30', null),
                temperature_max: null,
                temperature_min: null,
            },
        ]);

        render(<WeatherTab trip={{ id: 7 }} />);

        const article = await screen.findByRole('article');

        expect(article).toHaveTextContent('High: Not available');
        expect(article).toHaveTextContent('Low: Not available');
    });

    it('handles weather API failures gracefully', async () => {
        api.get.mockRejectedValue(new Error('Network error'));

        render(<WeatherTab trip={{ id: 7 }} />);

        expect(
            await screen.findByText(
                'Weather is unavailable right now. Your trip plan still works.'
            )
        ).toBeInTheDocument();
    });
});
