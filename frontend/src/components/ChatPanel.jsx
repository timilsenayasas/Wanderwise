import { useEffect, useId, useRef, useState } from 'react';
import { api } from '../api/client';
import { describePlanChange, NOTHING_CHANGED } from '../lib/planChanges';
import { usePrefersReducedMotion } from '../lib/motion';
import Button from './Button';
import Card from './Card';
import Icon from './Icon';
import Spinner from './Spinner';
import './ChatPanel.css';

const MAX_LENGTH = 2000;
const COUNTER_FROM = 1800; // the counter shows once the message is longer than this

const EXAMPLES = ['Make day 2 more relaxed', 'Add more local food', 'Keep it under budget'];

const UNDONE = 'Undone. Your plan is back to how it was before your last change.';

/**
 * A7: change the saved plan by asking in plain words (POST /trips/{id}/plan/refine).
 * A14: "Undo last change" (POST /trips/{id}/plan/undo) shows while plan.can_undo is true.
 * Messages live in page state only. The parent gets the new plan through onPlanUpdated.
 *
 *   <ChatPanel tripId={7} plan={plan} onPlanUpdated={setPlan} disabled={planning} onBusyChange={setBusy} />
 */
export default function ChatPanel({ tripId, plan, onPlanUpdated, disabled = false, onBusyChange }) {
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState('');
  const [waiting, setWaiting] = useState(false);
  const [undoing, setUndoing] = useState(false);
  const nextId = useRef(0);
  const logRef = useRef(null);
  const boxRef = useRef(null);
  const reducedMotion = usePrefersReducedMotion();
  const id = useId();
  const titleId = `${id}-title`;
  const examplesId = `${id}-examples`;
  const boxId = `${id}-box`;
  const counterId = `${id}-counter`;
  const noteId = `${id}-note`;

  const message = draft.trim();
  const busy = waiting || undoing;
  const canSend = message.length > 0 && !busy && !disabled;
  const canUndo = Boolean(plan?.can_undo);
  const showCounter = draft.length > COUNTER_FROM;

  // Keep the newest message in view, scrolling only the list (not the page).
  useEffect(() => {
    const log = logRef.current;
    if (!log) return;
    const top = log.scrollHeight;
    if (typeof log.scrollTo === 'function') {
      log.scrollTo({ top, behavior: reducedMotion ? 'auto' : 'smooth' });
    } else {
      log.scrollTop = top;
    }
  }, [messages, waiting, reducedMotion]);

  function addMessage(role, text, extra = {}) {
    nextId.current += 1;
    const added = { id: nextId.current, role, text, ...extra };
    setMessages((list) => [...list, added]);
  }

  function fillExample(text) {
    setDraft(text);
    boxRef.current?.focus();
  }

  async function send() {
    if (!canSend) return;
    addMessage('user', message);
    setWaiting(true);
    onBusyChange?.(true);
    try {
      const result = await api.post(`/trips/${tripId}/plan/refine`, { message });
      const reply = describePlanChange(plan, result);
      addMessage('reply', reply, { updated: reply !== NOTHING_CHANGED });
      onPlanUpdated(result);
      setDraft('');
    } catch (err) {
      // The typed text stays in the box, so Send works as a retry.
      addMessage('error', err.message || 'Could not change your plan. Please try again.');
    } finally {
      setWaiting(false);
      onBusyChange?.(false);
      boxRef.current?.focus();
    }
  }

  async function undo() {
    if (!canUndo || busy || disabled) return;
    setUndoing(true);
    onBusyChange?.(true);
    try {
      const result = await api.post(`/trips/${tripId}/plan/undo`);
      onPlanUpdated(result);
      addMessage('reply', UNDONE, { updated: true });
    } catch (err) {
      addMessage('error', err.message || 'Could not undo your last change. Please try again.');
    } finally {
      setUndoing(false);
      onBusyChange?.(false);
      // The button is disabled while loading (and gone after a success), so keep focus in the panel.
      boxRef.current?.focus();
    }
  }

  function onSubmit(event) {
    event.preventDefault();
    send();
  }

  // Enter sends; Shift+Enter (or Enter while typing with an input method) adds a line.
  function onKeyDown(event) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send();
    }
  }

  return (
    <Card as="section" padding="md" className="chat-panel" aria-labelledby={titleId}>
      <h3 id={titleId}>Change your plan with AI</h3>
      <p className="chat-panel__hint">
        Ask for changes like &lsquo;make day 2 more relaxed&rsquo; or &lsquo;add a cooking class&rsquo;. Your plan
        updates right away.
      </p>

      {/* Focusable so keyboard users can scroll it. */}
      <ol
        ref={logRef}
        className="chat-panel__log"
        role="log"
        aria-live="polite"
        aria-label="Conversation about your plan"
        tabIndex={messages.length > 0 || waiting ? 0 : undefined}
      >
        {messages.map((item) => (
          <li key={item.id} className={`chat-panel__msg chat-panel__msg--${item.role}`}>
            {item.role === 'error' ? (
              <p role="alert">{item.text}</p>
            ) : (
              <>
                <span className="visually-hidden">{item.role === 'user' ? 'You: ' : 'WanderWise: '}</span>
                <p>{item.text}</p>
                {item.updated && <span className="chat-panel__tag">Plan updated</span>}
              </>
            )}
          </li>
        ))}
        {waiting && (
          <li className="chat-panel__msg chat-panel__msg--reply chat-panel__msg--waiting">
            <Spinner size="sm" decorative />
            <p>Updating your plan… this can take up to a minute.</p>
          </li>
        )}
      </ol>

      {canUndo && (
        <div className="chat-panel__undo">
          <Button
            variant="secondary"
            size="sm"
            onClick={undo}
            loading={undoing}
            loadingText="Undoing…"
            disabled={waiting || disabled}
            aria-describedby={disabled ? noteId : undefined}
          >
            <Icon name="undo" size={18} /> Undo last change
          </Button>
        </div>
      )}

      {messages.length === 0 && !waiting && (
        <div className="chat-panel__examples">
          <p className="chat-panel__hint" id={examplesId}>
            Try one:
          </p>
          <ul className="chat-panel__chips" aria-labelledby={examplesId}>
            {EXAMPLES.map((text) => (
              <li key={text}>
                <Button variant="secondary" size="sm" onClick={() => fillExample(text)}>
                  {text}
                </Button>
              </li>
            ))}
          </ul>
        </div>
      )}

      <form className="chat-panel__form" onSubmit={onSubmit}>
        <label htmlFor={boxId} className="chat-panel__label">
          Message
        </label>
        <textarea
          ref={boxRef}
          id={boxId}
          className="chat-panel__input"
          rows={3}
          maxLength={MAX_LENGTH}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={onKeyDown}
          readOnly={busy}
          aria-describedby={showCounter ? counterId : undefined}
        />
        <div className="chat-panel__footer">
          <div className="chat-panel__status">
            {showCounter && (
              <span id={counterId} className="chat-panel__counter">
                {draft.length.toLocaleString()} / {MAX_LENGTH.toLocaleString()}
              </span>
            )}
            {disabled && (
              <span id={noteId} className="chat-panel__note">
                Wait for the new plan to finish first.
              </span>
            )}
          </div>
          <Button
            type="submit"
            variant="accent"
            loading={waiting}
            loadingText="Sending…"
            disabled={!canSend}
            aria-describedby={disabled ? noteId : undefined}
          >
            Send
          </Button>
        </div>
      </form>
    </Card>
  );
}
