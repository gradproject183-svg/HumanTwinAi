import { describe, expect, it } from '@jest/globals';

import { parseDate, parseNumber } from '@/components/form';
import { aboutToBody, goalToBody, type AboutDraft } from '@/components/profile';

const blank: AboutDraft = {
  name: 'Mona',
  dob: '',
  sex: null,
  pregnancy: 'unknown',
  height: '',
  weight: '',
  budget: '',
  location: '',
};

describe('profile form helpers', () => {
  it('sends empty fields as null (unknown), never zero, and leaves weight out', () => {
    const { body, errors } = aboutToBody(blank);
    expect(errors).toEqual({});
    expect(body).toEqual({
      name: 'Mona',
      date_of_birth: null,
      sex: null,
      pregnancy: 'unknown',
      height_cm: null,
      budget: null,
      location: null,
    });
    expect('weight_kg' in body).toBe(false);
  });

  it('keeps the pregnancy answer, and does not ask men', () => {
    expect(aboutToBody({ ...blank, sex: 'female', pregnancy: 'no' }).body.pregnancy).toBe('no');
    expect('pregnancy' in aboutToBody({ ...blank, sex: 'male', pregnancy: 'no' }).body).toBe(false);
  });

  it('accepts a decimal comma and checks ranges and dates', () => {
    expect(aboutToBody({ ...blank, weight: '70,5', height: '165' }).body).toMatchObject({
      weight_kg: 70.5,
      height_cm: 165,
    });
    expect(aboutToBody({ ...blank, height: '10' }).errors.height).toBeTruthy();
    expect(aboutToBody({ ...blank, dob: '1998-02-30' }).errors.dob).toBeTruthy();
    expect(aboutToBody({ ...blank, name: ' ' }).errors.name).toBeTruthy();
  });

  it('parses numbers and dates strictly', () => {
    expect(parseNumber('')).toBeUndefined();
    expect(Number.isNaN(parseNumber('abc'))).toBe(true);
    expect(parseDate('2026-12-17')).toBe('2026-12-17');
    expect(parseDate('17/12/2026')).toBeNull();
  });

  it('builds a goal with its unit, or explains what is missing', () => {
    expect(goalToBody({ type: null, target: '', date: '' }).error).toBe('Choose a goal.');
    expect(goalToBody({ type: 'weight_loss', target: '65', date: '2027-06-01' }).body).toEqual({
      goal_type: 'weight_loss',
      target_value: 65,
      target_unit: 'kg',
      target_date: '2027-06-01',
    });
  });
});
