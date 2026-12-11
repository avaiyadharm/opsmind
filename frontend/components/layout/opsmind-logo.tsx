import Image from "next/image";

export function OpsMindLogo() {
  return (
    <>
      <Image src="/opsmind-logo-black.png" alt="OpsMind" width={900} height={264} className="h-auto w-36 dark:hidden" />
      <Image src="/opsmind-logo-white.png" alt="OpsMind" width={900} height={264} className="hidden h-auto w-36 dark:block" />
    </>
  );
}
