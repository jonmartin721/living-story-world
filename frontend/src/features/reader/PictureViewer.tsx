import { X } from "lucide-react";
import { Modal } from "../../components/Dialog";
import { IconButton } from "../../components/IconButton";

export type Picture = { address: string; label: string };

/** A picture in full. A click anywhere closes it. */
export function PictureViewer({
  picture,
  onClose,
}: {
  picture: Picture;
  onClose: () => void;
}) {
  return (
    <Modal className="viewer" aria-label={picture.label} onClose={onClose}>
      <img src={picture.address} alt={picture.label} onClick={onClose} />
      <IconButton icon={X} label="Close" className="pill" onClick={onClose} />
    </Modal>
  );
}
