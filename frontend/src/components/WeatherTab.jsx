
import { useEffect, useState } from 'react';
import { api } from '../api/client';
import Icon from './Icon';
import './WeatherTab.css';

const UNIT_KEY = 'wanderwise-weather-unit';

function getSavedUnit() {
    try {
        return localStorage.getItem(UNIT_KEY) === 'F' ? 'F' : 'C';
    } catch {
        return 'C';
    }
}

function formatTemperature(value, unit) {
    if (value == null || !Number.isFinite(value)) {
        return 'Not available';
    }

    const temperature = unit === 'F'
        ? (value * 9) / 5 + 32
        : value;

    return `${Math.round(temperature)}°${unit}`;
}

function getWeatherCondition(day) {
    if (day.type === 'seasonal_average') {
        return { icon: '🌡️', label: 'Historical average' };
    }

    if (day.type === 'unavailable') {
        return { icon: '❔', label: 'Weather unavailable' };
    }

    const code = day.weather_code;

    if (code === 0) return { icon: '☀️', label: 'Clear sky' };
    if (code === 1 || code === 2) {
        return { icon: '🌤️', label: 'Partly cloudy' };
    }
    if (code === 3) return { icon: '☁️', label: 'Overcast' };
    if ([45, 48].includes(code)) {
        return { icon: '🌫️', label: 'Fog' };
    }
    if ([51, 53, 55, 56, 57].includes(code)) {
        return { icon: '🌦️', label: 'Drizzle' };
    }
    if ([61, 63, 65, 66, 67, 80, 81, 82].includes(code)) {
        return { icon: '🌧️', label: 'Rain' };
    }
    if ([71, 73, 75, 77, 85, 86].includes(code)) {
        return { icon: '❄️', label: 'Snow' };
    }
    if ([95, 96, 99].includes(code)) {
        return { icon: '⛈️', label: 'Thunderstorm' };
    }

    return { icon: '❔', label: 'Conditions unavailable' };
}

function isOutdoorActivity(activity) {
    const category = (activity.category || '').trim().toLowerCase();
    const text = [
        activity.name,
        activity.description,
    ].filter(Boolean).join(' ').toLowerCase();

    if (/\b(indoor|museum|gallery|aquarium|shopping mall)\b/.test(text)) {
        return false;
    }

    if (category === 'nature') return true;

    return /\b(outdoor|outdoors|hike|hiking|trek|trekking|beach|park|garden|walking tour|bike tour|cycling|kayaking|rafting|safari|waterfall|picnic|snorkeling|boat tour|open-air)\b/.test(text);
}

function hasRainWarning(day, itinerary) {
    if (day.type !== 'forecast') return false;

    const rainyCodes = [
        51, 53, 55, 56, 57,
        61, 63, 65, 66, 67,
        80, 81, 82, 95, 96, 99,
    ];

    const rainExpected =
        (day.precipitation_probability != null &&
            day.precipitation_probability >= 50) ||
        rainyCodes.includes(day.weather_code);

    if (!rainExpected) return false;

    const plannedDay = itinerary?.days?.find(
        (item) => item.date === day.date
    );

    return plannedDay?.activities?.some(isOutdoorActivity) ?? false;
}

export default function WeatherTab({ trip, itinerary }) {
    const [weather, setWeather] = useState(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');
    const [unit, setUnit] = useState(getSavedUnit);

    function changeUnit(nextUnit) {
        setUnit(nextUnit);

        try {
            localStorage.setItem(UNIT_KEY, nextUnit);
        } catch {
            // The switch still works if browser storage is unavailable.
        }
    }

    useEffect(() => {
        if (!trip?.id) {
            setWeather(null);
            setError('');
            setLoading(false);
            return;
        }

        let active = true;

        async function loadWeather() {
            setLoading(true);
            setError('');
            setWeather(null);

            try {
                const data = await api.get(`/trips/${trip.id}/weather`);
                if (active) setWeather(data);
            } catch {
                if (active) {
                    setError(
                        'Weather is unavailable right now. Your trip plan still works.'
                    );
                }
            } finally {
                if (active) setLoading(false);
            }
        }

        loadWeather();

        return () => {
            active = false;
        };
    }, [trip?.id]);

    if (loading) return <p role="status">Loading weather...</p>;

    if (error) return <p role="status">{error}</p>;

    if (!weather?.days?.length) {
        return (
            <p role="status">
                {weather?.message || 'No weather information available.'}
            </p>
        );
    }

    return (
        <section className="weather-tab" aria-label="Trip weather">
            <div className="weather-header">
                <div>
                    <h2>Weather for {weather.destination}</h2>
                    <p>
                        Daily forecasts and historical averages for your travel dates.
                    </p>
                </div>

                <div className="weather-units" role="group" aria-label="Temperature unit">
                    <button
                        type="button"
                        aria-pressed={unit === 'F'}
                        aria-label="Fahrenheit"
                        onClick={() => changeUnit('F')}
                    >
                        °F
                    </button>
                    <button
                        type="button"
                        aria-pressed={unit === 'C'}
                        aria-label="Celsius"
                        onClick={() => changeUnit('C')}
                    >
                        °C
                    </button>
                </div>
            </div>

            <div className="weather-days">
                {weather.days.map((day) => {
                    const condition = getWeatherCondition(day);

                    return (
                        <article key={day.date} className="weather-day">
                            <h3>{day.date}</h3>

                            <div className="weather-condition">
                                <span className="weather-icon" aria-hidden="true">
                                    {condition.icon}
                                </span>
                                <strong>{condition.label}</strong>
                            </div>

                            <p className="weather-label">{day.label}</p>

                            {day.type !== 'unavailable' ? (
                                <>
                                    <div className="weather-temperatures">
                                        <p>
                                            High: <strong>{formatTemperature(day.temperature_max, unit)}</strong>
                                        </p>
                                        <p>
                                            Low: <strong>{formatTemperature(day.temperature_min, unit)}</strong>
                                        </p>
                                    </div>

                                    {day.type === 'forecast' && (
                                        <p>
                                            Chance of rain:{' '}
                                            {day.precipitation_probability != null
                                                ? `${day.precipitation_probability}%`
                                                : 'not available'}
                                        </p>
                                    )}

                                    {day.type === 'seasonal_average' && (
                                        <p>
                                            Based on {day.years_used} historical years. Not a forecast.
                                        </p>
                                    )}

                                    {hasRainWarning(day, itinerary) && (
                                        <div className="weather-warning">
                                            <Icon name="alert" size={20} />
                                            <p>
                                                Rain may affect outdoor activities.
                                                Consider an indoor alternative.
                                            </p>
                                        </div>
                                    )}
                                </>
                            ) : (
                                <p>Weather data is unavailable for this date.</p>
                            )}
                        </article>
                    );
                })}
            </div>

            <p className="weather-attribution">
                Weather data by{' '}
                <a
                    href="https://open-meteo.com/"
                    target="_blank"
                    rel="noopener noreferrer"
                >
                    Open-Meteo.com
                </a>
            </p>
        </section>
    );
}
