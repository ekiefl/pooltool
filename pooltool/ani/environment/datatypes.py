from abc import ABC, abstractmethod

from pooltool.objects.table.datatypes import Table


class Environment(ABC):
    """The scenery and lights around the table

    An instance lives for one scene: :meth:`init` loads it around the table and
    :meth:`teardown` takes it all away again.
    """

    @abstractmethod
    def init(self, table: Table) -> None:
        """Load the scenery and lights around the table

        The scene node must exist.
        """

    @abstractmethod
    def teardown(self) -> None:
        """Remove every node, light, and light setting that :meth:`init` added"""
