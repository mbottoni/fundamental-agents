import type { Metadata } from 'next';
import SceneSheet from '@/components/office/scene/SceneSheet';

export const metadata: Metadata = {
  title: 'Office scene',
  robots: { index: false, follow: false },
};

export default function ScenePage() {
  return <SceneSheet />;
}
