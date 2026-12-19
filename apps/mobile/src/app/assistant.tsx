import type { AssistantReply } from '@humantwin/api-client';
import { useRef, useState } from 'react';
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  StyleSheet,
  TextInput,
  View,
  type ScrollViewInstance,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AssistantMessage, Bubble, Chips } from '@/components/chat';
import { Button, FormError } from '@/components/form';
import { Txt } from '@/components/ui';
import { QUICK_ACTIONS, sendMessage } from '@/lib/assistant';
import { colors, radius, space, type } from '@/theme/tokens';

type Turn = { id: number; text: string; reply: AssistantReply | null; error: string | null };

/** The assistant. The conversation lives only on this screen: it is not stored on the phone or the server. */
export default function AssistantScreen() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const scroll = useRef<ScrollViewInstance>(null);
  const follow = useRef(false); // scroll down for a new message, not while the user edits a card above

  const ask = async (id: number, text: string) => {
    const update = (patch: Partial<Turn>) => setTurns((all) => all.map((t) => (t.id === id ? { ...t, ...patch } : t)));
    setBusy(true);
    follow.current = true;
    update({ error: null });
    try {
      const reply = await sendMessage(text);
      follow.current = true;
      update({ reply });
    } catch (e) {
      update({ error: e instanceof Error ? e.message : 'The assistant could not answer. Try again.' });
    } finally {
      setBusy(false);
    }
  };
  const send = (words: string) => {
    const text = words.trim();
    if (!text || busy) return;
    const id = turns.length;
    setTurns([...turns, { id, text, reply: null, error: null }]);
    setDraft('');
    void ask(id, text);
  };

  return (
    <SafeAreaView style={styles.screen} edges={['bottom']}>
      <KeyboardAvoidingView
        style={styles.screen}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
        keyboardVerticalOffset={90}>
        <ScrollView
          ref={scroll}
          style={styles.screen}
          contentContainerStyle={styles.list}
          keyboardShouldPersistTaps="handled"
          onContentSizeChange={() => {
            if (follow.current) scroll.current?.scrollToEnd({ animated: true });
            follow.current = false;
          }}>
          <Txt variant="bodySmall">
            Ask in English or Arabic. Answers come from your record and fixed checks. Nothing is saved until you tap
            Save, and this chat is not stored.
          </Txt>
          {turns.length === 0 ? <Chips items={QUICK_ACTIONS} onPick={send} disabled={busy} /> : null}
          {turns.map((t, i) => (
            <View key={t.id} style={styles.turn}>
              <Bubble from="user" text={t.text} />
              {t.reply ? (
                <AssistantMessage reply={t.reply} last={i === turns.length - 1} busy={busy} onSuggestion={send} />
              ) : t.error ? (
                <>
                  <FormError message={t.error} />
                  <Button
                    testID="retry"
                    title="Try again"
                    kind="secondary"
                    disabled={busy}
                    onPress={() => void ask(t.id, t.text)}
                  />
                </>
              ) : (
                <ActivityIndicator testID="thinking" color={colors.twin} style={styles.thinking} />
              )}
            </View>
          ))}
        </ScrollView>
        <View style={styles.bar}>
          <TextInput
            testID="message"
            accessibilityLabel="Message to the assistant"
            placeholder="Can I eat…? · أكلت إيه؟"
            placeholderTextColor={colors.grey}
            value={draft}
            maxLength={300}
            onChangeText={setDraft}
            onSubmitEditing={() => send(draft)}
            submitBehavior="submit"
            returnKeyType="send"
            style={styles.input}
          />
          <Button testID="send" title="Send" busy={busy} disabled={!draft.trim()} onPress={() => send(draft)} />
        </View>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  list: { padding: space.md, gap: space.md },
  turn: { gap: space.sm },
  thinking: { alignSelf: 'flex-start', margin: space.sm },
  bar: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    padding: space.sm,
    borderTopWidth: 1,
    borderTopColor: colors.border,
    backgroundColor: colors.surface,
  },
  input: {
    ...type.body,
    flex: 1,
    minHeight: 48,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.button,
    paddingHorizontal: space.md,
    backgroundColor: colors.bg,
  },
});
