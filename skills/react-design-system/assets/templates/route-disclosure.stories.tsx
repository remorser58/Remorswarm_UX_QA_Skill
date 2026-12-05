import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";
import { RouteDisclosure } from "./route-disclosure";

const meta = {
  title: "Patterns/Route disclosure",
  component: RouteDisclosure,
  args: { label: "Review the first route checkpoint", children: "Confirm that the return action stays in view." },
} satisfies Meta<typeof RouteDisclosure>;
export default meta;

type Story = StoryObj<typeof meta>;

export const KeyboardRecovery: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const trigger = canvas.getByRole("button", { name: meta.args.label });
    trigger.focus();
    await userEvent.keyboard("{Enter}");
    await waitFor(() => expect(canvas.getByText(meta.args.children)).toBeVisible());
    await userEvent.keyboard("{Enter}");
    await expect(trigger).toHaveAttribute("aria-expanded", "false");
    await waitFor(() => expect(canvas.queryByText(meta.args.children)).not.toBeInTheDocument());
    await expect(trigger).toHaveFocus();
  },
};

export const NarrowLabel: Story = {
  globals: { viewport: { value: "mobile320", isRotated: false } },
  args: { label: "검토할 경로의 변경 내역과 이전 단계로 돌아가는 방법 확인하기" },
};
