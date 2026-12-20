import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import type { Privacy } from '@humantwin/api-client';
import { fireEvent, render, screen } from '@testing-library/react-native';

// jest.mock calls below are hoisted above these imports by babel-jest.
import DeleteAccountScreen from '@/app/delete-account';
import { privacySections } from '@/lib/privacy';

const mockDelete = jest.fn<(password: string) => Promise<void>>();
jest.mock('expo-router', () => ({ useRouter: () => ({ back: jest.fn() }) }));
jest.mock('@/lib/health/sync', () => ({ forgetHealth: jest.fn(async () => undefined) }));
jest.mock('@/lib/auth', () => ({
  useAuth: () => ({ user: { email: 'sara@example.com' }, deleteAccount: mockDelete }),
}));

const facts: Privacy = {
  updated: '2026-12-19',
  photo_analysis: 'own_server',
  photo_provider: null,
  sentence_reading: 'off',
  sentence_provider: null,
  draft_photo_hours: 24,
  contact: null,
};
const text = (p: Privacy) =>
  privacySections(p)
    .flatMap((s) => s.lines)
    .join('\n');

describe('privacy notice', () => {
  it('says where photos go for each server setting', () => {
    expect(text(facts)).toContain('not sent to another company');
    expect(text({ ...facts, photo_analysis: 'off' })).toContain('switched off');
    const cloud = text({ ...facts, photo_analysis: 'cloud', photo_provider: 'Groq' });
    expect(cloud).toContain('sent to Groq');
    expect(cloud).not.toContain('not sent to another company');
  });

  it('says where quick-add sentences go', () => {
    expect(text(facts)).toContain('read by fixed rules');
    expect(text({ ...facts, sentence_reading: 'cloud', sentence_provider: 'Groq' })).toContain('is sent to Groq');
  });

  it('shows the contact, or says that it is missing', () => {
    expect(text(facts)).toContain('has not added a contact address');
    expect(text({ ...facts, contact: 'team@example.com' })).toContain('team@example.com');
  });
});

describe('delete account', () => {
  beforeEach(() => {
    mockDelete.mockReset();
  });

  it('needs the password and a second yes', async () => {
    mockDelete.mockResolvedValue(undefined);
    await render(<DeleteAccountScreen />);
    await fireEvent.press(screen.getByTestId('delete-continue'));
    expect(screen.queryByTestId('delete-forever')).toBeNull();
    await fireEvent.changeText(screen.getByTestId('delete-password'), 'my password');
    await fireEvent.press(screen.getByTestId('delete-continue'));
    expect(mockDelete).not.toHaveBeenCalled();
    await fireEvent.press(screen.getByTestId('delete-forever'));
    expect(mockDelete).toHaveBeenCalledWith('my password');
  });

  it('shows why nothing was deleted and lets the user try again', async () => {
    mockDelete.mockRejectedValue(new Error('The password is not correct. Nothing was deleted.'));
    await render(<DeleteAccountScreen />);
    await fireEvent.changeText(screen.getByTestId('delete-password'), 'wrong');
    await fireEvent.press(screen.getByTestId('delete-continue'));
    await fireEvent.press(screen.getByTestId('delete-forever'));
    expect(await screen.findByText(/Nothing was deleted/)).toBeTruthy();
    expect(screen.getByTestId('delete-continue')).toBeTruthy();
  });
});
