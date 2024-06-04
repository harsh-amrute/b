from django.shortcuts import render
from rest_framework.views import APIView
from rest_framework import status
from mto_app.models import MTOOrderData, ProjectionOrder, BOMHeader, BOMDetail, CalculateBOMRequirement, SKUMaster, BatchwiseComponentAllocation , ProjectionOrderDetails, PendingOrder
from mto_app.common.commonfunctions import api_response , CustomPagination
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi
from django.db.models import Prefetch
import logging

logger = logging.getLogger(__name__)

# Get API to fetch reposts based on report name
class ProcurementPlanningView(APIView):
    pagination_class = CustomPagination

    @swagger_auto_schema(
        manual_parameters=[
            openapi.Parameter(
                'releaseDate',
                openapi.IN_QUERY,
                description="Select the business query parameter",
                type=openapi.TYPE_STRING,
                
            ),
        ],
        responses={200: 'Success', 404: 'Not Found'}
    )
    def get(self, request, format=None):
        try:
            release_date = request.GET.get('releaseDate')
            logger.info(f"Received GET request with releaseDate: {release_date}")

            if not release_date:
                logger.error("releaseDate parameter is required")
                return api_response(error="releaseDate parameter is required", status_code=status.HTTP_400_BAD_REQUEST)

            # Fetch MTOOrderData
            order_ids = MTOOrderData.objects.filter(actual_released_date__lte=release_date).values_list('order_id', flat=True)
            logger.info("Fetched order_ids")

            # Filter ProjectionOrderData based on the extracted order_ids
            order_related_item_codes = ProjectionOrderDetails.objects.filter(order_id__in=order_ids).values_list('item_code', flat=True)
            item_codes = list(order_related_item_codes)
            logger.info("Fetched Item codes related to orders")

            # Query BOMHeader to find bom_srl_no where parent_item_code matches item_code
            bom_entries = BOMHeader.objects.filter(parent_item_code__in=item_codes).values('parent_item_code', 'bom_srl_no')
            item_code_to_bom_srl_no = {entry['parent_item_code']: entry['bom_srl_no'] for entry in bom_entries}
            logger.info("Fetched BOM entries")

            # Fetch component_item_code from BOMDetail table based on bom_srl_no
            bom_details = BOMDetail.objects.filter(bom_srl_no__in=item_code_to_bom_srl_no.values()).values('bom_srl_no_id', 'component_item_code')
            bom_srl_no_to_component_item_code = {}
            for detail in bom_details:
                bom_srl_no_to_component_item_code.setdefault(detail['bom_srl_no_id'], []).append(detail['component_item_code'])
            logger.info("Fetched BOM details")

            #Create a list to store component_item_codes not present in BOMHeader table
            final_component_item_codes = self.find_component_item_codes(bom_srl_no_to_component_item_code)
            logger.info("Fetched Final component item codes")

            # Fetch order_ids from CalculateBOMRequirement table based on final_component_item_codes
            order_id_mapping = CalculateBOMRequirement.objects.filter(component_item_code__in=final_component_item_codes).values('component_item_code', 'order_id')
            component_to_order_map = {}
            for entry in order_id_mapping:
                component_to_order_map.setdefault(entry['component_item_code'], []).append(entry['order_id'])
            logger.info("Fetched Component to order map data")

            # fetch children(order) related details
            all_order_ids = {order_id for order_ids in component_to_order_map.values() for order_id in order_ids}
            mto_orderdata_map = {mo['order_id']: mo for mo in MTOOrderData.objects.filter(order_id__in=all_order_ids).values('order_id', 'color', 'due_date', 'actual_released_date', 'bpp')}
            projection_order_map = {po['order_id']: po for po in ProjectionOrder.objects.filter(order_id__in=all_order_ids).values('order_id', 'cust_name', 'cust_code')}
            all_component_allocations = BatchwiseComponentAllocation.objects.filter(order_id__in=all_order_ids, item_code__in=final_component_item_codes).values('order_id', 'item_code', 'line_item', 'order_qty', 'stock_on_hand', 'stock_in_qc', 'stock_in_transit', 'order_remaining','srl_no')
            component_allocation_map = {}
            for allocation in all_component_allocations:
                component_allocation_map.setdefault((allocation['order_id'], allocation['item_code']), []).append(allocation)
            logger.info("Fetched Component allocation map details")

            response_data = []
            pending_orders_map = {po['item_code']: po['order_qty'] for po in PendingOrder.objects.filter(item_code__in=final_component_item_codes, type="Purchase").values('item_code', 'order_qty')}
            skumaster_map = {sku['item_code']: sku['item_description'] for sku in SKUMaster.objects.filter(item_code__in=final_component_item_codes).values('item_code', 'item_description')}
            bomdetail_map = {bd['component_item_code']: bd['component_uom'] for bd in BOMDetail.objects.filter(component_item_code__in=final_component_item_codes).values('component_item_code', 'component_uom')}
            logger.info("Fetched maps for pending orders, SKU master, and BOM details")

            for component_item_code, order_ids in component_to_order_map.items():
                description = skumaster_map.get(component_item_code)
                component_detail = bomdetail_map.get(component_item_code)
                total_pending_order_qty = pending_orders_map.get(component_item_code, 0)

                rm_object = {
                    "cp": [],
                    "rm": component_item_code,
                    "rmd": description if description else '',
                    "nooi": len(set(order_ids)),
                    "uom": component_detail if component_detail else '',
                    "req": 0,
                    "gap": 0,
                    "ppo": total_pending_order_qty,
                    "eas": 0,
                    "children": []
                }

                (rm_object, total_oq, total_soh, total_siqc, total_sit, color_count) = self.process_order_data(order_ids, component_item_code, rm_object, mto_orderdata_map, projection_order_map, component_allocation_map)

                rm_object["req"] = total_oq
                rm_object["soh"] = total_soh
                rm_object["siqc"] = total_siqc
                rm_object["sit"] = total_sit
                rm_object["tsfs"] = total_soh

                total_orders = sum(color_count.values())
                if total_orders > 0:
                    color_percentages = {color: round((count / total_orders) * 100) for color, count in color_count.items()}
                else:
                    color_percentages = {color: 0 for color in color_count}

                rm_object["cp"] = [color_percentages]
                response_data.append(rm_object)
            logger.info("Procurement report data prepared successfully")

            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(response_data, request)

            return paginator.get_paginated_response(paginated_response_data, msg="Procurement Reports fetched successfully", status_code=status.HTTP_200_OK)

        except Exception as e:
            return api_response(error=f"Object does not exist: {str(e)}", status_code=status.HTTP_400_BAD_REQUEST)
        
    
    #Returns a list to store component_item_codes not present in BOMHeader table
    def find_component_item_codes(self, bom_srl_no_to_component_item_code):
        final_component_item_codes = set()
        all_component_item_codes = {item_code for codes in bom_srl_no_to_component_item_code.values() for item_code in codes}

        bom_headers = BOMHeader.objects.filter(parent_item_code__in=all_component_item_codes)
        logger.info("Fetched BOM headers for component item codes")

        parent_to_bom_srl_no = {header.parent_item_code: header.bom_srl_no for header in bom_headers}

        component_codes_with_headers = set(parent_to_bom_srl_no.keys())
        component_codes_without_headers = all_component_item_codes - component_codes_with_headers

        final_component_item_codes.update(component_codes_without_headers)

        prefetch_details = Prefetch('bom_headers', queryset=BOMDetail.objects.only('bom_srl_no', 'component_item_code'))
        bom_headers = BOMHeader.objects.filter(bom_srl_no__in=parent_to_bom_srl_no.values()).prefetch_related(prefetch_details)
        logger.info("Prefetched BOM details")

        new_component_codes = set()
        for header in bom_headers:
            for detail in header.bom_headers.all():
                new_component_codes.add(detail.component_item_code)

        new_bom_headers = BOMHeader.objects.filter(parent_item_code__in=new_component_codes).values_list('parent_item_code', flat=True)
        new_bom_headers_set = set(new_bom_headers)
        final_component_item_codes.update(new_component_codes - new_bom_headers_set)
        logger.info("Final component item codes after processing BOM details")

        return list(final_component_item_codes)

    # Fetch child(order) and rm related details
    def process_order_data(self, order_ids, component_item_code, rm_object, mto_orderdata_map, projection_order_map, component_allocation_map):
        total_oq = 0
        total_soh = 0
        total_siqc = 0
        total_sit = 0
        unique_combinations = set()
        color_count = {"B": 0, "R": 0, "Y": 0, "G": 0, "W": 0, "Bl": 0}

        for order in order_ids:
            mto_orderdata = mto_orderdata_map.get(order)
            order_details = projection_order_map.get(order)
            allocation_data_list = component_allocation_map.get((order, component_item_code), [])

            for allocation_data in allocation_data_list:
                unique_combination = (allocation_data['order_id'], allocation_data['line_item'], allocation_data['order_qty'], allocation_data['stock_on_hand'], allocation_data['stock_in_qc'], allocation_data['stock_in_transit'], allocation_data['order_remaining'], allocation_data['srl_no'])
                if unique_combination in unique_combinations:
                    continue
                unique_combinations.add(unique_combination)

                oq = allocation_data['order_qty']
                soh = allocation_data['stock_on_hand']
                siqc = allocation_data['stock_in_qc']
                sit = allocation_data['stock_in_transit']
                total_oq += oq
                total_soh += soh
                total_siqc += siqc
                total_sit += sit

                color = mto_orderdata['color'] if mto_orderdata else ''
                if color == "Black":
                    color_count["B"] += 1
                elif color == "Red":
                    color_count["R"] += 1
                elif color == "Yellow":
                    color_count["Y"] += 1
                elif color == "Green":
                    color_count["G"] += 1
                elif color == "White":
                    color_count["W"] += 1
                elif color == "Blue":
                    color_count["Bl"] += 1

                rm_object["children"].append({
                    "on": order,
                    "lid": allocation_data['line_item'],
                    "oq": allocation_data['order_qty'],
                    "cn": order_details['cust_name'] if order_details else '',
                    "cc": order_details['cust_code'] if order_details else '',
                    "odd": mto_orderdata['due_date'] if mto_orderdata else '',
                    "ord": mto_orderdata['actual_released_date'] if mto_orderdata else '',
                    "clr": color,
                    "bpp": mto_orderdata['bpp'] if mto_orderdata else '',
                    "aq": soh + siqc + sit,
                    "pend": allocation_data['order_remaining'],
                    "sno": allocation_data['srl_no']
                })

        logger.info("Processed order data for component_item_code")
        return rm_object, total_oq, total_soh, total_siqc, total_sit, color_count
