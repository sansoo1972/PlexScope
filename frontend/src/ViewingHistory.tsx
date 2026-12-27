import { useEffect, useState } from 'react';
import {
  fetchViewingHistory,
  fetchViewingProfile,
  type PlaybackUserProfile,
  type ViewingHistory,
} from './api';

type Period = '7d' | '30d' | '365d' | 'all';
type Media = 'both' | 'movies' | 'tv';
type Sort = 'watch_time' | 'completed_plays' | 'unique_titles';

const duration = (seconds: number) => {
  if (seconds < 60) return `${Math.round(seconds)} sec`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const remainder = minutes % 60;
  return remainder ? `${hours} hr ${remainder} min` : `${hours} hr`;
};

const date = (value: string | null) =>
  value
    ? new Intl.DateTimeFormat(undefined, {
        dateStyle: 'medium',
        timeStyle: 'short',
      }).format(new Date(value))
    : 'Date unavailable';

function Poster({ ratingKey, title }: { ratingKey: string; title: string }) {
  const [failed, setFailed] = useState(false);
  return failed ? (
    <div
      className="viewing-poster-fallback"
      aria-label={`${title} artwork unavailable`}
    >
      <span>Artwork unavailable</span>
    </div>
  ) : (
    <img
      className="viewing-poster"
      src={`/api/artwork/${encodeURIComponent(ratingKey)}`}
      alt={`${title} poster from Plex`}
      loading="lazy"
      onError={() => setFailed(true)}
    />
  );
}

export default function ViewingHistoryView() {
  const [period, setPeriod] = useState<Period>('30d');
  const [media, setMedia] = useState<Media>('both');
  const [sort, setSort] = useState<Sort>('watch_time');
  const [history, setHistory] = useState<ViewingHistory | null>(null);
  const [profile, setProfile] = useState<PlaybackUserProfile | null>(null);
  const [expandedItem, setExpandedItem] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    fetchViewingHistory(period, media, sort, controller.signal)
      .then((result) => {
        setHistory(result);
        setProfile(null);
      })
      .catch(() => {
        if (!controller.signal.aborted)
          setError('Viewing history could not be loaded.');
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [period, media, sort]);

  async function openProfile(userId: string) {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    try {
      setProfile(
        await fetchViewingProfile(userId, period, media, controller.signal),
      );
    } catch {
      setError('This viewing profile could not be loaded.');
    } finally {
      setLoading(false);
    }
  }

  const result = profile ?? history;
  return (
    <section
      className="panel viewing-history"
      aria-labelledby="viewing-history-title"
    >
      <div className="section-heading viewing-heading">
        <div>
          <h2 id="viewing-history-title">Viewing history</h2>
          <p>Ranked Plex users, recent plays, and repeat watches</p>
        </div>
        <div className="viewing-filters">
          <label>
            <span>Period</span>
            <select
              value={period}
              onChange={(event) => setPeriod(event.target.value as Period)}
            >
              <option value="7d">7 days</option>
              <option value="30d">30 days</option>
              <option value="365d">Year</option>
              <option value="all">All recorded</option>
            </select>
          </label>
          <label>
            <span>Media</span>
            <select
              value={media}
              onChange={(event) => setMedia(event.target.value as Media)}
            >
              <option value="both">Movies and TV</option>
              <option value="movies">Movies</option>
              <option value="tv">TV</option>
            </select>
          </label>
          {!profile && (
            <label>
              <span>Rank by</span>
              <select
                value={sort}
                onChange={(event) => setSort(event.target.value as Sort)}
              >
                <option value="watch_time">Observed watch time</option>
                <option value="completed_plays">Completed plays</option>
                <option value="unique_titles">Unique titles</option>
              </select>
            </label>
          )}
        </div>
      </div>
      {error && (
        <p className="viewing-message" role="alert">
          {error}
        </p>
      )}
      {result && (
        <div className={`viewing-status ${result.status}`} role="status">
          <span>{result.message}</span>
          <span>
            Coverage from {date(result.coverage_start)}
            {result.last_synced_at
              ? ` · synced ${date(result.last_synced_at)}`
              : ''}
          </span>
        </div>
      )}
      <p className="viewing-explainer">
        Watch time counts only playback observed by PlexScope as the media
        position advanced. Plex history may add plays without watch duration;
        those durations and completion states stay unknown. A locally observed
        play is marked complete after playback crosses 90%.
      </p>
      {loading && (
        <p className="viewing-message" role="status">
          Loading viewing history…
        </p>
      )}
      {!loading && profile && (
        <>
          <button className="viewing-back" onClick={() => setProfile(null)}>
            ← All users
          </button>
          <div className="viewing-profile-title">
            <div className="eyebrow">PLEX USER PROFILE</div>
            <h3>{profile.display_name}</h3>
          </div>
          <div className="viewing-profile-grid">
            <section>
              <h3>Recently watched</h3>
              {profile.recent_events.length ? (
                <div className="viewing-event-list">
                  {profile.recent_events.map((event) => (
                    <article className="viewing-event" key={event.event_id}>
                      <Poster
                        ratingKey={event.rating_key}
                        title={event.title}
                      />
                      <div>
                        <strong>{event.title}</strong>
                        {event.year && <span>{event.year}</span>}
                        {event.episode_title && (
                          <span>{event.episode_title}</span>
                        )}
                        <span>{date(event.viewed_at)}</span>
                        <span>
                          {event.completion === 'unknown'
                            ? 'Completion unknown'
                            : event.completion}
                        </span>
                        <span>
                          {event.observed_seconds === null
                            ? 'Watch time unavailable'
                            : `${duration(event.observed_seconds)} observed`}
                        </span>
                      </div>
                    </article>
                  ))}
                </div>
              ) : (
                <p className="viewing-message">
                  No plays were recorded for this period.
                </p>
              )}
            </section>
            <section>
              <h3>Most rewatched</h3>
              {profile.most_rewatched.length ? (
                <div className="viewing-repeat-list">
                  {profile.most_rewatched.map((item) =>
                    (() => {
                      const itemKey = `${item.media_type}-${item.item_id}`;
                      const datesId = `viewing-dates-${itemKey}`;
                      const expanded = expandedItem === itemKey;
                      return (
                        <article className="viewing-repeat" key={itemKey}>
                          <Poster
                            ratingKey={item.rating_key}
                            title={item.title}
                          />
                          <div>
                            <strong>{item.title}</strong>
                            {item.year && <span>{item.year}</span>}
                            <span>
                              {item.completed_plays} completed plays ·{' '}
                              {item.repeat_plays} repeats
                            </span>
                            <span>First {date(item.first_watched_at)}</span>
                            <span>Latest {date(item.last_watched_at)}</span>
                            <span>
                              {item.observed_watch_seconds
                                ? `${duration(item.observed_watch_seconds)} observed`
                                : 'Watch time unavailable'}
                            </span>
                            <button
                              className="viewing-date-toggle"
                              aria-expanded={expanded}
                              aria-controls={datesId}
                              onClick={() =>
                                setExpandedItem(expanded ? null : itemKey)
                              }
                            >
                              {expanded
                                ? 'Hide recorded play dates'
                                : 'Show recorded play dates'}
                            </button>
                            {expanded && (
                              <ul className="viewing-dates" id={datesId}>
                                {item.watch_dates.map((watchedAt) => (
                                  <li key={watchedAt}>{date(watchedAt)}</li>
                                ))}
                              </ul>
                            )}
                          </div>
                        </article>
                      );
                    })(),
                  )}
                </div>
              ) : (
                <p className="viewing-message">
                  No title was recorded more than once in this period.
                </p>
              )}
            </section>
          </div>
        </>
      )}
      {!loading &&
        !profile &&
        history &&
        (history.users.length ? (
          <div className="viewing-table-wrap">
            <table className="viewing-table">
              <thead>
                <tr>
                  <th scope="col">Rank · user</th>
                  <th scope="col">Observed watch time</th>
                  <th scope="col">Completed plays</th>
                  <th scope="col">Unique titles</th>
                  <th scope="col">Recent activity</th>
                </tr>
              </thead>
              <tbody>
                {history.users.map((user, index) => (
                  <tr key={user.user_id}>
                    <td>
                      <button
                        className="viewing-user-link"
                        onClick={() => void openProfile(user.user_id)}
                      >
                        <span>{index + 1}</span>
                        <strong>{user.display_name}</strong>
                      </button>
                    </td>
                    <td>
                      {duration(user.observed_watch_seconds)}{' '}
                      <small>
                        ({user.observed_event_count}/{user.recorded_events}{' '}
                        observed)
                      </small>
                    </td>
                    <td>{user.completed_plays}</td>
                    <td>{user.unique_titles}</td>
                    <td>{date(user.last_activity)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="viewing-message">
            No viewing events are available for this period and media filter.
          </p>
        ))}
    </section>
  );
}
