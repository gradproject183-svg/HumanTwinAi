import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import type { Review, SharePermission } from '@humantwin/api-client';
import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';

import SharingScreen from '@/app/sharing';
import AddShareScreen from '@/app/sharing/add';
import { ReviewView } from '@/components/review';

const mockPush = jest.fn();
const mockReplace = jest.fn();
const mockStop = jest.fn();
const mockShare = jest.fn((_v: unknown, o?: { onSuccess?: () => void }) => o?.onSuccess?.());
const mockLookup = jest.fn(async (_code: string) => ({ name: 'Dr. Salma', license_number: 'L-1' }));
let mockShares: SharePermission[] = [];

jest.mock('expo-router', () => ({ useRouter: () => ({ push: mockPush, replace: mockReplace }) }));
jest.mock('@/lib/queries', () => ({ useIdempotencyKey: () => ({ key: 'k', renew: jest.fn() }) }));
jest.mock('@/lib/sharing', () => ({
  SCOPES: ['profile', 'meals', 'daily_records', 'medications', 'recommendations'].map((v) => ({
    value: v,
    label: v,
    detail: `about ${v}`,
  })),
  scopeLabel: (s: string) => s,
  useShares: () => ({ data: mockShares, isLoading: false, isError: false, refetch: jest.fn() }),
  useStopSharing: () => ({ mutate: mockStop, isPending: false, error: null }),
  useShare: () => ({ mutate: mockShare, isPending: false, error: null }),
  lookupDietitian: (code: string) => mockLookup(code),
}));

const permission = (over: Partial<SharePermission>): SharePermission => ({
  permission_id: 'p1',
  dietitian: { name: 'Dr. Salma', license_number: 'L-1' },
  scopes: ['meals'],
  status: 'active',
  granted_at: '2026-12-01T10:00:00Z',
  revoked_at: null,
  ...over,
});
const check = (check_type: string, result: string, rule: string | null = null) => ({
  check_type,
  result,
  text: `${check_type} text`,
  rule,
  rule_text: null,
  sources: [],
  queries_run: 1,
});
const review = (over: object) =>
  ({
    review_id: 'v1',
    recommendation_id: 'r1',
    decision: 'approve',
    reason: 'Good portion.',
    reviewed_at: '2026-12-19T10:00:00Z',
    reviewer_name: 'Dr. Salma',
    reviewer_license: 'L-1',
    revision: null,
    earlier_attempts: 0,
    ...over,
  }) as unknown as Review;

beforeEach(() => {
  jest.clearAllMocks();
  mockShares = [];
});

describe('Sharing', () => {
  it('says when nothing is shared', async () => {
    await render(<SharingScreen />);
    expect(screen.getByText('You are not sharing anything now.')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('add-share'));
    expect(mockPush).toHaveBeenCalledWith('/sharing/add');
  });

  it('stops sharing only after a second tap, and lists ended shares', async () => {
    mockShares = [
      permission({}),
      permission({ permission_id: 'p0', status: 'revoked', revoked_at: '2026-12-02T10:00:00Z' }),
    ];
    await render(<SharingScreen />);
    expect(screen.getByText(/not verified/)).toBeTruthy();
    expect(screen.getByTestId('ended')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('stop'));
    expect(mockStop).not.toHaveBeenCalled();
    await fireEvent.press(screen.getByTestId('stop-confirm'));
    expect(mockStop).toHaveBeenCalledWith('p1');
  });

  it('shows who the code belongs to first, and starts with nothing chosen', async () => {
    await render(<AddShareScreen />);
    await fireEvent.changeText(screen.getByTestId('code'), 'ABCD-2345');
    await fireEvent.press(screen.getByTestId('look'));
    await waitFor(() => expect(screen.getByText('Dr. Salma')).toBeTruthy());
    expect(screen.getByText(/has not verified this licence/)).toBeTruthy();
    for (const box of screen.getAllByRole('checkbox')) expect(box.props.accessibilityState.checked).toBe(false);
    expect(screen.getByTestId('share').props.accessibilityState.disabled).toBe(true);
    await fireEvent.press(screen.getByTestId('scope-recommendations'));
    expect(screen.getByText(/but not your allergies/)).toBeTruthy();
    await fireEvent.press(screen.getByTestId('share'));
    expect(mockShare.mock.calls[0][0]).toEqual({
      body: { share_code: 'ABCD-2345', scopes: ['recommendations'] },
      key: 'k',
    });
    expect(mockReplace).toHaveBeenCalledWith('/sharing');
  });
});

describe('Review', () => {
  it('shows the decision, the reason and who wrote it', async () => {
    await render(<ReviewView review={review({ decision: 'reject', reason: 'Too salty.' })} />);
    expect(screen.getByText('Not recommended')).toBeTruthy();
    expect(screen.getByText('“Too salty.”')).toBeTruthy();
    expect(screen.getByText(/will not be suggested to you again/)).toBeTruthy();
    expect(screen.getByText(/original suggestion is below, unchanged/)).toBeTruthy();
  });

  it('does not show a changed meal that did not pass, only the check that stopped it', async () => {
    const revision = {
      status: 'WITHHELD',
      message: null,
      note: null,
      outdated_reason: null,
      twin_version: 3,
      meal: null,
      checks: [check('allergies', 'FAILED', 'R1')],
    };
    await render(<ReviewView review={review({ decision: 'revise', revision })} />);
    expect(screen.getByText(/did not pass your checks, so it is not shown/)).toBeTruthy();
    expect(screen.getByText('Change stopped')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('check-allergies'));
    expect(screen.getByText('allergies text')).toBeTruthy();
    expect(JSON.stringify(screen.toJSON())).not.toMatch(/\b(un)?safe\b/i);
  });

  it('shows a cleared change with its foods, and warns when the record changed after it', async () => {
    const revision = {
      status: 'OUTDATED',
      message: null,
      note: null,
      outdated_reason: 'This changed after the revision was checked: allergies.',
      twin_version: 3,
      meal: {
        name: 'Koshari (revised)',
        items: [{ food_id: 'f', name: 'Lentils', grams: 50, fdc_id: '1', food_name: 'Lentils' }],
        totals: { complete: true, nutrients: [] },
      },
      checks: [check('allergies', 'PASSED')],
    };
    await render(<ReviewView review={review({ decision: 'revise', revision })} />);
    expect(screen.getByText('50 g')).toBeTruthy();
    expect(screen.getByText(/until it is checked again/)).toBeTruthy();
  });
});
