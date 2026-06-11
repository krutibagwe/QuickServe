"use client";

import { motion } from "framer-motion";
import { Mic, Languages, CreditCard, BarChart } from "lucide-react";

const features = [
  {
    title: "Voice Ordering",
    description:
      "Place your order naturally through speech. No screens, no delays.",
    icon: <Mic className="h-8 w-8 text-violet-400" />,
  },
  {
    title: "Multilingual Support",
    description:
      "Understand Indian languages and Hinglish for wider accessibility.",
    icon: <Languages className="h-8 w-8 text-violet-400" />,
  },
  {
    title: "Seamless UPI Payments",
    description:
      "Pay instantly via UPI right in the assistant or at the counter.",
    icon: <CreditCard className="h-8 w-8 text-violet-400" />,
  },
  {
    title: "Smart Analytics",
    description:
      "Get real-time order trends and insights for better operations.",
    icon: <BarChart className="h-8 w-8 text-violet-400" />,
  },
];

export function FeaturesSection() {
  return (
    <section className="relative mx-auto max-w-7xl px-6 py-40" id="features">
      <h2 className="mb-12 text-center font-michroma text-3xl font-bold tracking-tight text-white md:text-5xl">
        Why QuickServe?
      </h2>

      <div className="grid gap-8 md:grid-cols-2 lg:grid-cols-4">
        {features.map((feature, index) => (
          <motion.div
            key={index}
            initial={{ opacity: 0, y: 30 }}
            whileInView={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.4, delay: index * 0.2 }}
            viewport={{ once: true }}
            className="rounded-2xl border border-neutral-800 bg-neutral-900/50 p-6 text-center shadow-[0_0_20px_rgba(99,62,238,0.15)] hover:shadow-[0_0_30px_rgba(99,62,238,0.35)] transition"
          >
            <div className="mb-4 flex justify-center">{feature.icon}</div>
            <h3 className="mb-2 font-sans text-lg text-white">
              {feature.title}
            </h3>
            <p className="text-sm text-neutral-400">{feature.description}</p>
          </motion.div>
        ))}
      </div>
    </section>
  );
}
