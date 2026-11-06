# Regular expression
import re
from typing import List

# Import abstract class
from ..model import AnnotationSet, Annotation
from . import AnnotationSerialiser

###############################################################################
# global constants
###############################################################################

HTK_UNIT = 10000000

###############################################################################
# Classes
###############################################################################


class HTKLabelSerialiser(AnnotationSerialiser):
    """Class to load annotations from HTK Label files

    Attributes
    ----------
    segments : dict
        A dictionary (containing only one key: "default") whose values are list of segments.
        Each segment is represented by a tuple (start, end, label)

    reference : list
        The default tier (so a list of segments!)

    """

    def load(self, htk_file) -> AnnotationSet:
        """Annotation extraction method.

        Parameters
        ----------
        htk_file : str
            The htk label file containing the annotations

        Returns
        -------
        dict
            A dictionary whose values are list of segments. Each segment is represented by a tuple (start, end, label)

        Raises
        ------
        NotImplementedError
            If the label is not correctly formatted
        """
        annotations: List[Annotation] = []

        with open(htk_file) as f:
            for line in f:
                # Preprocess
                line = line.strip()
                elts = line.split()
                assert len(elts) == 3

                # Convert to seconds
                start_time = int(elts[0]) / HTK_UNIT
                end_time = int(elts[1]) / HTK_UNIT

                # Extract monophone label
                m = re.search("-(.+?)\\+", elts[2])
                if m:
                    label = m.group(1)
                else:
                    m = re.search("([a-zA-Z][a-zA-Z0-9]*)$", elts[2])
                    if m:
                        label = m.group(1)
                    else:
                        raise NotImplementedError("label not correct : " + elts[2])

                # Finalize by adding everything to the list
                annotation: Annotation = Annotation(start_time, end_time, label)
                annotations.append(annotation)

        an_dict = dict()
        an_dict["default"] = annotations
        annotation_set: AnnotationSet = AnnotationSet(an_dict, set())
        return annotation_set

    def save(self, output_file, annotation_set: AnnotationSet) -> None:
        """Save the annotations in HTK label format ("start end label", times in 100 ns units)

        HTK label files contain only one tier: it is an error to save several tiers.
        """
        tiers = [name for name in annotation_set.annotations if name not in annotation_set.ignored]
        if len(tiers) != 1:
            raise ValueError(f"HTK label files contain exactly one tier ({len(tiers)} visible tiers)")

        with open(output_file, "w") as f_out:
            for annotation in annotation_set.annotations[tiers[0]]:
                start = int(round(annotation.start_time * HTK_UNIT))
                end = int(round(annotation.end_time * HTK_UNIT))
                label = annotation.label.strip() or "sil"
                f_out.write(f"{start} {end} {label}\n")
