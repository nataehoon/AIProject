from modules.db_repository import execute_select_query
from config import RAG_SIMILARITY
import json

def _search_similar_entity(v_data: list[float]):
    entity_query = """
                    SELECT
                        job_id,
                        embedding <=> %s::vector AS distance,
                        1 - (embedding <=> %s::vector) AS similarity
                    FROM graph_entities
                    WHERE embedding IS NOT NULL AND 1 - (embedding <=> %s::vector) >= %s
                    ORDER BY embedding <=> %s::vector
                    LIMIT 10
                    """

    entity_params = (v_data, v_data, v_data, RAG_SIMILARITY, v_data)

    entity_results = execute_select_query(entity_query, entity_params,)

    return entity_results

def _search_similar_document(v_data: list[float], job_id_list: list[str]):
    query = ""
    params = ()
    if job_id_list:
        query = """
                SELECT 
                    A.document_id,
                    A.title,
                    A.content,
                    B.job_id,
                    embedding <=> %s::vector AS distance,
                    1 - (embedding <=> %s::vector) AS similarity
                FROM graph_documents A
                JOIN graph_document_jobs B
                ON A.document_id = B.document_id
                WHERE B.job_id = ANY(%s) AND embedding IS NOT NULL
                    AND 1 - (A.embedding <=> %s::vector) >= %s
                ORDER BY A.embedding <=> %s::vector
                LIMIT 5
                """

        params = (v_data, v_data, job_id_list, v_data, RAG_SIMILARITY, v_data)
    else:
        query = """
                SELECT 
                    A.document_id,
                    A.title,
                    A.content,
                    B.job_id,
                    embedding <=> %s::vector AS distance,
                    1 - (embedding <=> %s::vector) AS similarity
                FROM graph_documents A
                JOIN graph_document_jobs B
                ON A.document_id = B.document_id
                WHERE A.embedding IS NOT NULL
                    AND 1 - (A.embedding <=> %s::vector) >= %s
                ORDER BY A.embedding <=> %s::vector
                LIMIT 5
                """

        params = (v_data, v_data, v_data, RAG_SIMILARITY, v_data)

    return execute_select_query(query, params)

def _get_rag_data(job_id_list: list[str]):
    entity_query = """
            SELECT
                entity_id,
                job_id,
                name,
                entity_type,
                description
            FROM graph_entities
            WHERE job_id = ANY(%s)
            """

    entity_params = (job_id_list,)

    relationship_query = """
                        SELECT
                            job_id,
                            source_entity_id,
                            target_entity_id,
                            relationship_type,
                            description
                        FROM graph_relationships
                        WHERE job_id = ANY(%s)
                        """

    relationship_params = (job_id_list,)

    entities = execute_select_query(entity_query, entity_params)
    relationships = execute_select_query(relationship_query, relationship_params)

    return entities, relationships

class RAGService:
    @staticmethod
    def get_rag_data(v_data: list[float]):
        entity_results = _search_similar_entity(v_data)

        print(f"entity_results: {entity_results}")

        job_id_list = []
        if entity_results:
            job_id_list = list({row.get("job_id") for row in entity_results if row.get("job_id") is not None})

        context_items = []
        document_results = _search_similar_document(v_data, job_id_list)
        print(f"document_results: {document_results}")
        if document_results:
            job_id_list = list({row.get("job_id") for row in document_results if row.get("job_id") is not None})

            entities, relationships = _get_rag_data(job_id_list)

            for index, doc in enumerate(document_results):
                entity_items = [entity for entity in entities if entity.get("job_id") == doc.get("job_id")]
                relationship_items = [rel for rel in relationships if rel.get("job_id") == doc.get("job_id")]

                llm_entites = [{
                    "name": entity.get("name"),
                    "type": entity.get("entity_type"),
                    "description": entity.get("description")
                } for entity in entity_items]
                
                llm_relationships = []
                entity_map = {entity.get("entity_id"): entity for entity in entity_items}
                for rel_item in relationship_items:
                    source_name = entity_map.get(rel_item.get("source_entity_id")).get("name")
                    target_name = entity_map.get(rel_item.get("target_entity_id")).get("name")
                    llm_relationships.append({
                        "source": source_name,
                        "target": target_name,
                        "type": rel_item.get("relationship_type"),
                        "description": rel_item.get("description")
                    })

                context_items.append({
                    "rank": index+1,
                    "paper":{
                        "document_id": doc.get("document_id"),
                        "job_id": doc.get("job_id"),
                        "title": doc.get("title"),
                        "content": doc.get("content"),
                        "distance": doc.get("distance"),
                        "similarity": doc.get("similarity")
                    },
                    "entities": llm_entites,
                    "relationships": llm_relationships
                })

        return json.dumps(
            context_items,
            ensure_ascii=False,
            indent=2,
            default=str
            )