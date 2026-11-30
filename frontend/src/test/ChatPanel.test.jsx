import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api, ApiError } from '../api/client';
import ChatPanel from '../components/ChatPanel';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal();
  return { ...actual, api: { post: vi.fn() } };
});

function activity(name, start_time) {
  return { name, start_time, end_time: '11:00', location: 'Downtown', estimated_cost: 20 };
}

const PLAN = {
  total_estimated_cost: 100,
  days: [{ id: 1, day_number: 1, date: '2026-11-05', activities: [activity('Art Institute', '09:00')] }],
  cost_items: [],
};

const NEW_PLAN = {
  total_estimated_cost: 140,
  days: [
    {
      id: 1,
      day_number: 1,
      date: '2026-11-05',
      activities: [activity('Art Institute', '09:00'), activity('Cooking class', '17:00')],
    },
  ],
  cost_items: [],
};

function renderPanel(props = {}) {
  const handlers = { onPlanUpdated: vi.fn(), onBusyChange: vi.fn() };
  render(<ChatPanel tripId={7} plan={PLAN} {...handlers} {...props} />);
  return handlers;
}

const UNDO_PLAN = { ...NEW_PLAN, can_undo: true };
const UNDONE = 'Undone. Your plan is back to how it was before your last change.';

const box = () => screen.getByRole('textbox', { name: 'Message' });
const sendButton = () => screen.getByRole('button', { name: /send/i });
const undoButton = () => screen.getByRole('button', { name: /undo last change|undoing/i });

beforeEach(() => {
  api.post.mockReset();
});

describe('ChatPanel', () => {
  it('shows example chips when empty, and a chip fills the box without sending', async () => {
    const user = userEvent.setup();
    renderPanel();

    expect(screen.getByRole('heading', { name: 'Change your plan with AI' })).toBeInTheDocument();
    expect(screen.getByRole('log', { name: 'Conversation about your plan' })).toBeEmptyDOMElement();
    expect(screen.getByRole('button', { name: 'Make day 2 more relaxed' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Keep it under budget' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Add more local food' }));

    expect(box()).toHaveValue('Add more local food');
    expect(box()).toHaveFocus();
    expect(api.post).not.toHaveBeenCalled();
  });

  it('sends with Enter but not with Shift+Enter', async () => {
    const user = userEvent.setup();
    api.post.mockResolvedValue(NEW_PLAN);
    renderPanel();

    await user.type(box(), 'add a cooking class');
    await user.keyboard('{Shift>}{Enter}{/Shift}');
    expect(api.post).not.toHaveBeenCalled();
    expect(box()).toHaveValue('add a cooking class\n');

    await user.keyboard('{Enter}');

    expect(api.post).toHaveBeenCalledTimes(1);
    expect(api.post).toHaveBeenCalledWith('/trips/7/plan/refine', { message: 'add a cooking class' });
  });

  it('shows the waiting state, then the reply, and hands over the new plan', async () => {
    const user = userEvent.setup();
    let finish;
    api.post.mockReturnValue(new Promise((resolve) => { finish = resolve; }));
    const { onPlanUpdated, onBusyChange } = renderPanel();

    await user.type(box(), 'add a cooking class{Enter}');

    const log = screen.getByRole('log');
    expect(log).toHaveTextContent('add a cooking class');
    expect(log).toHaveTextContent('Updating your plan… this can take up to a minute.');
    expect(box()).toHaveAttribute('readonly');
    expect(sendButton()).toBeDisabled();
    expect(onBusyChange).toHaveBeenLastCalledWith(true);

    finish(NEW_PLAN);

    expect(await screen.findByText('Plan updated')).toBeInTheDocument();
    expect(log).toHaveTextContent('Done. I added 1 stop. New plan estimate: $140 (was $100).');
    expect(log).not.toHaveTextContent('Updating your plan');
    expect(onPlanUpdated).toHaveBeenCalledWith(NEW_PLAN);
    expect(onBusyChange).toHaveBeenLastCalledWith(false);
    expect(box()).toHaveValue('');
    expect(box()).not.toHaveAttribute('readonly');
    expect(box()).toHaveFocus();
    expect(screen.queryByRole('button', { name: 'Add more local food' })).not.toBeInTheDocument();
  });

  it('shows the server message on error, keeps the text, and sending again works', async () => {
    const user = userEvent.setup();
    api.post
      .mockRejectedValueOnce(new ApiError('The AI planner is busy right now. Please try again in a minute.', 503))
      .mockResolvedValueOnce(NEW_PLAN);
    const { onPlanUpdated } = renderPanel();

    await user.type(box(), 'add a cooking class{Enter}');

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The AI planner is busy right now. Please try again in a minute.',
    );
    expect(screen.getByRole('log')).not.toHaveTextContent('Updating your plan');
    expect(box()).toHaveValue('add a cooking class');
    expect(onPlanUpdated).not.toHaveBeenCalled();

    await user.click(sendButton());

    expect(await screen.findByText('Plan updated')).toBeInTheDocument();
    expect(api.post).toHaveBeenCalledTimes(2);
    expect(api.post).toHaveBeenLastCalledWith('/trips/7/plan/refine', { message: 'add a cooking class' });
    expect(onPlanUpdated).toHaveBeenCalledWith(NEW_PLAN);
  });

  it('disables Send when the box is empty or only spaces', async () => {
    const user = userEvent.setup();
    renderPanel();

    expect(sendButton()).toBeDisabled();
    await user.type(box(), '   ');
    expect(sendButton()).toBeDisabled();
    await user.keyboard('{Enter}');
    expect(api.post).not.toHaveBeenCalled();

    await user.type(box(), 'more food');
    expect(sendButton()).toBeEnabled();
  });

  it('disables Send while a new plan is being made', async () => {
    const user = userEvent.setup();
    renderPanel({ disabled: true });

    await user.type(box(), 'more food{Enter}');

    expect(sendButton()).toBeDisabled();
    expect(screen.getByText('Wait for the new plan to finish first.')).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
  });

  it('shows a character counter only near the limit', async () => {
    const user = userEvent.setup();
    renderPanel();

    await user.click(box());
    await user.paste('a'.repeat(1800));
    expect(screen.queryByText(/\/ 2,000/)).not.toBeInTheDocument();

    await user.paste('a');
    expect(screen.getByText('1,801 / 2,000')).toBeInTheDocument();
    expect(box()).toHaveAttribute('maxlength', '2000');
  });

  it('tags a reply "Plan updated" only when something changed', async () => {
    const user = userEvent.setup();
    api.post.mockResolvedValue(PLAN);
    renderPanel();

    await user.type(box(), 'make it better{Enter}');

    await waitFor(() => expect(screen.getByRole('log')).toHaveTextContent("I couldn't find anything to change"));
    expect(screen.queryByText('Plan updated')).not.toBeInTheDocument();
  });

  describe('Undo last change (A14)', () => {
    it('is hidden when there is nothing to undo', () => {
      renderPanel({ plan: { ...PLAN, can_undo: false } });

      expect(screen.queryByRole('button', { name: /undo/i })).not.toBeInTheDocument();
    });

    it('shows when the last chat change can be undone, even with an empty chat', () => {
      renderPanel({ plan: UNDO_PLAN });

      expect(undoButton()).toHaveAccessibleName('Undo last change');
      expect(undoButton()).toBeEnabled();
    });

    it('undoes the change, hands over the restored plan and says so', async () => {
      const user = userEvent.setup();
      let finish;
      api.post.mockReturnValue(new Promise((resolve) => { finish = resolve; }));
      const { onPlanUpdated, onBusyChange } = renderPanel({ plan: UNDO_PLAN });

      await user.click(undoButton());

      expect(api.post).toHaveBeenCalledWith('/trips/7/plan/undo');
      expect(undoButton()).toHaveTextContent('Undoing…');
      expect(undoButton()).toBeDisabled();
      expect(box()).toHaveAttribute('readonly');
      expect(onBusyChange).toHaveBeenLastCalledWith(true);

      finish(PLAN);

      expect(await screen.findByText(UNDONE)).toBeInTheDocument();
      expect(onPlanUpdated).toHaveBeenCalledWith(PLAN);
      expect(onBusyChange).toHaveBeenLastCalledWith(false);
      expect(box()).not.toHaveAttribute('readonly');
      expect(box()).toHaveFocus();
    });

    it('is disabled while a message is sending', async () => {
      const user = userEvent.setup();
      api.post.mockReturnValue(new Promise(() => {}));
      renderPanel({ plan: UNDO_PLAN });

      await user.type(box(), 'add a cooking class{Enter}');

      expect(undoButton()).toBeDisabled();
      await user.click(undoButton());
      expect(api.post).toHaveBeenCalledTimes(1);
      expect(api.post).toHaveBeenCalledWith('/trips/7/plan/refine', { message: 'add a cooking class' });
    });

    it('is disabled while a new plan is being made', async () => {
      const user = userEvent.setup();
      renderPanel({ plan: UNDO_PLAN, disabled: true });

      expect(undoButton()).toBeDisabled();
      await user.click(undoButton());
      expect(api.post).not.toHaveBeenCalled();
    });

    it('shows the server message on error and keeps the plan', async () => {
      const user = userEvent.setup();
      api.post.mockRejectedValue(new ApiError('Nothing to undo.', 404));
      const { onPlanUpdated } = renderPanel({ plan: UNDO_PLAN });

      await user.click(undoButton());

      expect(await screen.findByRole('alert')).toHaveTextContent('Nothing to undo.');
      expect(onPlanUpdated).not.toHaveBeenCalled();
      expect(screen.queryByText(UNDONE)).not.toBeInTheDocument();
      expect(undoButton()).toBeEnabled();
    });
  });
});
