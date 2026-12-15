import logging
from typing import Dict, Iterable, List, Optional, Set

import intervaltree
from pymongo.errors import BulkWriteError, DuplicateKeyError

from scout.exceptions import IntegrityError

LOG = logging.getLogger(__name__)
QUERY_FIELD_EXISTS = {"$exists": True, "$ne": None}


class GeneHandler(object):
    def load_hgnc_gene(self, gene_obj):
        """Add a gene object with transcripts to the database

        Arguments:
            gene_obj(dict)

        """
        # LOG.debug("Loading gene %s, build %s into database" %
        #             (gene_obj['hgnc_symbol'], gene_obj['build']))
        res = self.hgnc_collection.insert_one(gene_obj)
        # LOG.debug("Gene saved")
        return res

    def load_hgnc_bulk(self, gene_objs):
        """Load a bulk of hgnc gene objects

        Raises IntegrityError if there are any write concerns

        Args:
            gene_objs(iterable(scout.models.hgnc_gene))

        Returns:
            result (pymongo.results.InsertManyResult)
        """

        LOG.info("Loading gene bulk with length %s", len(gene_objs))
        try:
            result = self.hgnc_collection.insert_many(gene_objs)
        except (DuplicateKeyError, BulkWriteError) as err:
            raise IntegrityError(err)

        return result

    def hgnc_gene_caption(
        self, hgnc_identifier: Optional[int] = None, build: Optional[str] = None
    ) -> Optional[dict]:
        """Fetch the current hgnc gene symbol and similar caption info for a gene in a lightweight dict
        Avoid populating transcripts, exons etc that would be added on a full gene object. Use hgnc_gene() if
        you need to use those.

        Args:
            hgnc_identifier(int)
            build(str or None)

        Returns:
            gene_caption(dict): light pymongo document with keys "hgnc_symbol", "description", "chromosome", "start", "end".
        """

        if not hgnc_identifier:
            return

        query = {"hgnc_id": int(hgnc_identifier)}

        if build in ["37", "38"]:
            query["build"] = build

        projection = {}  # fields to return in query results
        for item in ["hgnc_id", "hgnc_symbol", "description", "chromosome", "start", "end"]:
            projection[item] = 1

        return self.hgnc_collection.find_one(query, projection)

    def hgnc_genes_by_id(
        self, hgnc_ids: Iterable[int], build: str = "37", fields: Optional[Iterable[str]] = None
    ) -> Dict[int, dict]:
        """Fetch several hgnc genes in one query, without transcripts.

        Args:
            hgnc_ids: HGNC ids of the genes to fetch
            build: "37" or "38", defaults to "37" for other values
            fields: gene fields to return, all fields if None. The hgnc_id is always included.

        Returns:
            A dict with hgnc_id as key and the gene document as value
        """
        build = str(build) if str(build) in ["37", "38"] else "37"
        hgnc_ids = list(set(hgnc_ids))
        if not hgnc_ids:
            return {}
        projection = None
        if fields is not None:
            projection = {field: 1 for field in fields}
            projection["hgnc_id"] = 1
        genes = self.hgnc_collection.find(
            {"hgnc_id": {"$in": hgnc_ids}, "build": build}, projection
        )
        return {gene["hgnc_id"]: gene for gene in genes}

    def hgnc_gene(self, hgnc_identifier, build="37"):
        """Fetch a hgnc gene

        Args:
            hgnc_identifier(int)
            build(str)

        Returns:
            gene_obj(HgncGene)
        """
        if build:
            build = str(build)
        if not build in ["37", "38"]:
            build = "37"
        query = {}
        try:
            # If the identifier is a integer we search for hgnc_id
            hgnc_identifier = int(hgnc_identifier)
            query["hgnc_id"] = hgnc_identifier
        except ValueError:
            # Else we seach for a hgnc_symbol
            query["hgnc_symbol"] = hgnc_identifier

        query["build"] = build
        gene_obj = self.hgnc_collection.find_one(query)
        if not gene_obj:
            return None

        gene_obj["transcripts"] = list(self.transcripts(build=build, hgnc_id=gene_obj["hgnc_id"]))

        return gene_obj

    def hgnc_id(self, hgnc_symbol, build="37"):
        """Query the genes with a hgnc symbol and return the hgnc id

        Args:
            hgnc_symbol(str)
            build(str)

        Returns:
            hgnc_id(int)
        """
        # LOG.debug("Fetching gene %s", hgnc_symbol)
        query = {"hgnc_symbol": hgnc_symbol, "build": str(build)}
        projection = {"hgnc_id": 1, "_id": 0}
        res = self.hgnc_collection.find(query, projection)
        for gene in res:
            return gene["hgnc_id"]

        return None

    def hgnc_ids(self) -> Set[int]:
        """Returns all HGNC IDs present in the hgnc_gene collection."""
        return set(self.hgnc_collection.distinct("hgnc_id"))

    def hgnc_genes(self, hgnc_symbol, build="37", search=False):
        """Fetch all hgnc genes that match a hgnc symbol

        Check both hgnc_symbol and aliases

        Args:
            hgnc_symbol(str)
            build(str): The build in which to search
            search(bool): if partial searching should be used

        Returns:
            pymongo.cursor
        """
        LOG.debug("Fetching genes with symbol %s" % hgnc_symbol)
        build_query = {}
        if str(build) in ["37", "38"]:
            build_query["build"] = str(build)

        if search:
            # first search for a full match
            query_full_match = {
                **self.get_query_alias_or_id(hgnc_symbol, build),
                **build_query,
            }
            nr_genes = self.nr_genes(query=query_full_match)
            if nr_genes != 0:
                return self.hgnc_collection.find(query_full_match)

            return self.hgnc_collection.find(
                {"aliases": {"$regex": hgnc_symbol, "$options": "i"}, **build_query}
            )
        return self.hgnc_collection.find({"aliases": hgnc_symbol, **build_query})

    def get_query_alias_or_id(self, hgnc_symbol, build):
        """Return query to search for hgnc-symbol or aliases"""
        query = {
            "$or": [
                {"aliases": hgnc_symbol},
                {"hgnc_id": int(hgnc_symbol) if hgnc_symbol.isdigit() else None},
            ],
        }
        if build in ["37", "38"]:
            query["build"] = str(build)
        return query

    def all_genes(self, build=None, add_transcripts=False, limit=100000):
        """Fetch all hgnc genes

        Args:
            build(str)
            add_transcripts(bool): If tx information should be added
            limit(int): If only a part of the genes should be added


            Returns:
                genes(iterable):
                limit(int): Maximum number of returned
        """
        build = build or "37"
        if build == "GRCh38":
            build = "38"

        LOG.debug("Fetching all genes")

        hgnc_tx = {}
        if add_transcripts:
            LOG.debug("Adding transcripts")
            for tx in self.transcripts(build=str(build)):
                hgnc_id = tx["hgnc_id"]
                if not hgnc_id in hgnc_tx:
                    hgnc_tx[hgnc_id] = []
                hgnc_tx[hgnc_id].append(tx)

        for i, gene_obj in enumerate(self.hgnc_collection.find({"build": str(build)})):
            if i > limit:
                break
            if add_transcripts:
                hgnc_id = gene_obj["hgnc_id"]
                tx_objs = hgnc_tx.get(hgnc_id)
                gene_obj["ens_transcripts"] = tx_objs
            yield gene_obj

    def nr_genes(self, build=None, query=None):
        """Return the number of hgnc genes in collection

        If build is used, return the number of genes of a certain build

        Args:
            build(str): geneome build. '37' or '38'

        Returns:
            result()
        """
        query = query or {}
        if build:
            LOG.debug("Fetching all genes from build %s", build)
            query["build"] = str(build)
        else:
            LOG.debug("Fetching all genes")

        nr = 0
        for nr, gene in enumerate(self.hgnc_collection.find(query), 1):
            pass
        return nr

    def drop_genes(self, build=None):
        """Delete the genes collection"""
        if build:
            LOG.info("Dropping the hgnc_gene collection, build %s", build)
            self.hgnc_collection.delete_many({"build": str(build)})
        else:
            LOG.info("Dropping the hgnc_gene collection")
            self.hgnc_collection.drop()

    def hgncid_to_gene(self, build: str, genes: Optional[List[dict]] = None) -> Dict[int, dict]:
        """Return a dictionary with hgnc_id as key and gene_obj as value."""
        hgnc_dict = {}
        LOG.info("Building hgncid_to_gene")
        if not genes:
            genes = self.hgnc_collection.find({"build": str(build)})

        for gene_obj in genes:
            hgnc_dict[gene_obj["hgnc_id"]] = gene_obj

        return hgnc_dict

    def hgncsymbol_to_gene(self, build="37", genes=None):
        """Return a dictionary with hgnc_symbol as key and gene_obj as value

        The result will have ONE entry for each gene in the database.
        (For a specific build)

        Args:
            build(str)
            genes(iterable(scout.models.HgncGene)):

        Returns:
            hgnc_dict(dict): {<hgnc_symbol(str)>: <gene(dict)>}

        """
        hgnc_dict = {}
        LOG.info("Building hgncsymbol_to_gene")
        if not genes:
            genes = self.hgnc_collection.find({"build": str(build)})

        for gene_obj in genes:
            hgnc_dict[gene_obj["hgnc_symbol"]] = gene_obj
        LOG.info("All genes fetched")
        return hgnc_dict

    def gene_by_symbol_or_aliases(self, symbol, build=None):
        """Return an iterable with only one gene when gene with a given symbol if found
           or a cursor with genes where the provided symbol is among the aliases.
        Args:
            symbol(str)
            build(str or None)

        Returns:
            res(list or pymongo.Cursor(dict)): return a list with one gene or a cursor with several gene dictionaries
        """
        query = {"hgnc_symbol": symbol}
        if build:
            query["build"] = str(build)

        res = self.hgnc_collection.find_one(query)
        if res:
            return [res]

        return self.gene_aliases(symbol, build=build)

    def aliases_for_symbol(self, symbol: str) -> Optional[list[str]]:
        """Return unique aliases for the provided symbol across builds 37 and 38.

        Args:
            symbol (str): Gene symbol.

        Returns:
            Optional[list[str]]: Unique gene aliases, or None if no symbol is provided.
        """
        if symbol is None:
            return None

        return list(
            dict.fromkeys(
                alias
                for build in ("37", "38")
                for gene in self.gene_aliases(symbol, build)
                for alias in gene.get("aliases", [])
            )
        )

    def gene_aliases(self, symbol, build="37"):
        """Return an iterable with hgnc_genes which have the provided symbol in the gene aliases
        Args:
            symbol(str)
            build(str)

        Returns:
            res(pymongo.Cursor(dict))
        """
        res = self.hgnc_collection.find({"aliases": symbol, "build": str(build)})
        return res

    def genes_by_coordinate(self, chromosome: str, pos: int, build: str = "37") -> list:
        """Return genes overlapping coordinate."""

        return list(
            self.hgnc_collection.find(
                {
                    "build": str(build),
                    "chromosome": chromosome,
                    "start": {"$lte": pos},
                    "end": {"$gte": pos},
                }
            )
        )

    def genes_by_interval(self, chromosome: str, start: int, end: int, build: str = "37") -> list:
        """Return genes overlapping an interval, wholly or partially."""

        return list(
            self.hgnc_collection.find(
                {
                    "build": str(build),
                    "chromosome": chromosome,
                    "start": {"$lte": end},
                    "end": {"$gte": start},
                }
            ).sort("start", 1)
        )

    def genes_by_alias(self, build=None, genes=None):
        """Return a dictionary with hgnc symbols as keys and a list of hgnc ids
             as value.

        If a gene symbol is listed as primary the list of ids will only consist
        of that entry if not the gene can not be determined so the result is a list
        of hgnc_ids

        Args:
            build(str)
            genes(iterable(scout.models.HgncGene)):

        Returns:
            alias_genes(dict): {<hgnc_alias>: {'true': <hgnc_id>, 'ids': {<hgnc_id_1>, <hgnc_id_2>, ...}}}
        """

        # Collect one entry for each alias symbol that exists
        alias_genes = {}

        if genes is None:
            genes_query = {"build": str(build)} if build else {}
            genes = self.hgnc_collection.find(
                genes_query, projection={"hgnc_id": 1, "hgnc_symbol": 1, "aliases": 1}
            )

        for gene in genes:
            hgnc_id = gene["hgnc_id"]
            hgnc_symbol = gene["hgnc_symbol"]

            for alias in gene["aliases"]:
                if alias not in alias_genes:
                    alias_genes[alias] = {"true": None, "ids": set()}

                alias_genes[alias]["ids"].add(hgnc_id)
                if alias == hgnc_symbol:
                    alias_genes[alias]["true"] = hgnc_id

        return alias_genes

    def ensembl_to_hgnc_id_mapping(self) -> Dict[str, int]:
        """Return a dictionary with Ensembl ids as keys and hgnc_ids as values

        Returns:
            mapping(dict): {"ENSG00000121410": 5, ...}
        """
        query = {
            "ensembl_id": QUERY_FIELD_EXISTS,
            "hgnc_id": QUERY_FIELD_EXISTS,
        }
        project = {"ensembl_id": 1, "hgnc_id": 1}
        result = self.hgnc_collection.find(query, project)
        mapping = {res["ensembl_id"]: res["hgnc_id"] for res in result}
        return mapping

    def hgnc_symbol_ensembl_id_mapping(self) -> Dict[str, str]:
        """Return a dictionary with HGNC symbols as keys and Ensembl ids as values.

        Returns:
           mapping(dict): {"A1BG": "ENSG00000121410".}
        """
        query = {
            "ensembl_id": QUERY_FIELD_EXISTS,
            "hgnc_symbol": QUERY_FIELD_EXISTS,
        }
        project = {"ensembl_id": 1, "hgnc_symbol": 1}
        result = self.hgnc_collection.find(query, project)
        mapping = {res["hgnc_symbol"]: res["ensembl_id"] for res in result}
        return mapping

    def ensembl_genes(self, build=None, add_transcripts=False, id_transcripts=False):
        """Return a dictionary with ensembl ids as keys and gene objects as value.

        Args:
            build(str)
            transcripts(bool): If transcripts should be included

        Returns:
            genes(dict): {<ensg_id>: gene_obj, ...}
        """
        build = build or "37"
        genes = {}
        if id_transcripts:
            add_transcripts = True

        for gene_obj in self.all_genes(build=build, add_transcripts=add_transcripts):
            ensg_id = gene_obj.get("ensembl_id")
            hgnc_id = gene_obj["hgnc_id"]
            transcript_objs = gene_obj.get("ens_transcripts")
            if id_transcripts and transcript_objs:
                gene_obj["id_transcripts"] = self.get_id_transcripts(
                    build=build, transcripts=transcript_objs
                )
            genes[ensg_id] = gene_obj

        LOG.info("Ensembl genes fetched")

        return genes

    def add_hgnc_id(self, genes):
        """Add the correct hgnc id to a set of genes with hgnc symbols

        Args:
            genes(list(dict)): A set of genes with hgnc symbols only

        """
        genes_by_alias = self.genes_by_alias()

        for gene in genes:
            id_info = genes_by_alias.get(gene["hgnc_symbol"])
            if not id_info:
                LOG.warning("Gene %s does not exist in scout", gene["hgnc_symbol"])
                continue
            gene["hgnc_id"] = id_info["true"]
            if not id_info["true"]:
                if len(id_info["ids"]) > 1:
                    LOG.warning(
                        "Gene %s has ambiguous value, please choose one hgnc id in result",
                        gene["hgnc_symbol"],
                    )
                gene["hgnc_id"] = ",".join([str(hgnc_id) for hgnc_id in id_info["ids"]])

    def get_coding_intervals(self, build="37", genes=None):
        """Return a dictionary with chromosomes as keys and interval trees as values

        Each interval represents a coding region of overlapping genes.

        Args:
            build(str): The genome build
            genes(iterable(scout.models.HgncGene)):

        Returns:
            intervals(dict): A dictionary with chromosomes as keys and overlapping genomic intervals as values
        """
        intervals = {}
        if not genes:
            genes = self.all_genes(build=build)
        LOG.info("Building interval trees...")
        for i, hgnc_obj in enumerate(genes):
            chrom = hgnc_obj["chromosome"]
            start = max((hgnc_obj["start"] - 5000), 1)
            end = hgnc_obj["end"] + 5000

            # If this is the first time a chromosome is seen we create a new
            # interval tree with current interval
            if chrom not in intervals:
                intervals[chrom] = intervaltree.IntervalTree()
                intervals[chrom].addi(start, end, i)
                continue

            res = intervals[chrom].overlap(start, end)

            # If the interval did not overlap any other intervals we insert it and continue
            if not res:
                intervals[chrom].addi(start, end, i)
                continue

            # Loop over the overlapping intervals
            for interval in res:
                # Update the positions to new max and mins
                if interval.begin < start:
                    start = interval.begin

                if interval.end > end:
                    end = interval.end

                # Delete the old interval
                intervals[chrom].remove(interval)

            # Add the new interval consisting och the overlapping ones
            intervals[chrom].addi(start, end, i)

        return intervals
