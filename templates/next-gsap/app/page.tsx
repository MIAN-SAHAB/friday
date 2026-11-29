import CtaReveal from "@/components/home/CtaReveal";
import Hero from "@/components/home/Hero";
import HorizontalProcess from "@/components/home/HorizontalProcess";
import Marquee from "@/components/home/Marquee";
import Proof from "@/components/home/Proof";
import StickyServices from "@/components/home/StickyServices";

// Homepage: six sections. Scroll scenes use tall parents with 100vh sticky children (no pin).
export default function Home() {
  return (
    <>
      <Hero />
      <Marquee />
      <StickyServices />
      <HorizontalProcess />
      <Proof />
      <CtaReveal />
    </>
  );
}
