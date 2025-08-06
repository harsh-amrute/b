from collections import Counter, defaultdict
from datetime import date, timedelta, datetime
from functools import reduce
from operator import and_
import re
from django.shortcuts import render
from rest_framework.views import APIView
from rest_framework import status
from mto_app.common.commonfunctions import filter_attribute_data_by_params , CustomExcelExport
from mto_app.models import (AdditionalStock, AllocationSequence, BatchwiseProcurementComponentAllocation, BatchwiseProductionComponentAllocation, CCRMaster, 
DBRSettings, DaywiseCoverageHistory, DaywiseCoverageRMDetails, ExcludedOrders, FreeRMStock, MTAStockGITData, MTOLineItemData, MTOOrderData, 
MasterItemProductionBatchsize, ProjectionOrder, BOMHeader, BOMDetail, CalculateBOMRequirement, BatchwiseComponentAllocation , ProjectionOrderDetails, 
PendingOrder, BatchwiseOrderAllocation, EcoStock, ReportConfiguration , OrderHistory , ItemMaster ,OrderData,ItemSupplierMapping,ComputedOrderAttributes, 
SimulationConfiguration, SimulationHistory, KitAllocation , PlantMaster)
from mto_app.common.commonfunctions import (api_response , CustomPagination, fetch_leaf_nodes, sort_key,get_item_batchsize,filter_order_data_by_params, 
get_daywise_coverage_history_orders_details,ExcelExportData , sort_color_priority , GetUserDetails, DataPermissionFilterForOrderData ,
get_color_mapping, is_batchwise_allocation, get_kit_allocation_data, get_order_fullkit_value , filter_order_history_data_by_params ,
 get_order_information , get_pagewise_data , MTOPagination , from_queryset_to_polars_df)
from .serializers import BatchwiseComponentAllocationSerializer
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi
from django.db.models import Prefetch,Subquery
import logging
from django.db.models import Sum, Q ,Count,CharField, Value, DecimalField, F, DateField, IntegerField, Case, When
from django.utils import timezone
from math import modf
from decimal import Decimal
from django.db import transaction
import pandas as pd
from mto_app.utils import DBR_Settings , HorizonEnum, eReportName, eChildName
import numpy as np
import itertools
from django.db.models.functions import Concat, Cast
from django.db.models import CharField
import polars as pl

logger = logging.getLogger(__name__)

# Get API to fetch reports based on report name
class ProcurementPlanningView(APIView):
    pagination_class = CustomPagination

    @swagger_auto_schema(
        manual_parameters=[
            openapi.Parameter(
                'releaseDate',
                openapi.IN_QUERY,
                description="Pass the release date",
                type=openapi.TYPE_STRING,
                
            ),
            openapi.Parameter(
                'ca',
                openapi.IN_QUERY,
                description='Pass the all order parameter',
                type=openapi.TYPE_INTEGER
            ),
            openapi.Parameter(
                'export', 
                openapi.IN_QUERY, 
                type=openapi.TYPE_INTEGER, 
                description='Excel export parameters'
            ), 
            openapi.Parameter(
                'report_name', 
                openapi.IN_QUERY, 
                type=openapi.TYPE_STRING, 
                description='report name parameter'
            ),
        ],
        responses={200: 'Success', 404: 'Not Found'}
    )

    def get(self, request): 
        return self.procurementPlanningData(request) 

    def put(self,request): 
        return self.procurementPlanningData(request,method = 'PUT') 
    

    def procurementPlanningData(self, request, format=None, method = 'GET'):
        try:
            headers = None
            if method == 'PUT':
                filter_data = request.data
                headers = filter_data.get('headers',{}) if filter_data else None
            else:
                filter_data = None
            data = request.data
            export = request.GET.get('export')
            export_param = bool(int(export)) if export else None

            isChildren_param = request.GET.get('isChildren')
            isChildren = bool(int(isChildren_param)) if isChildren_param else False

            report_name = request.GET.get('report_name')

            completely_available = request.GET.get('ca')
            completely_available_param = bool(int(completely_available)) if completely_available else None
            release_date = request.GET.get('releaseDate')
            logger.info(f"Received GET request with releaseDate: {release_date}")

            if not release_date:
                logger.error("releaseDate parameter is required")
                return api_response(error="releaseDate parameter is required", status_code=status.HTTP_400_BAD_REQUEST)

            product_permissions,location_permissions,is_admin = GetUserDetails(data)
            logger.info('Permission data is fetched from the payload')
            # Fetch OrderData for filter
            orders = OrderData.objects.filter(actual_released_date__lte=release_date).values_list('order_id', 'line_id',
                'ccr__ccr_id', 'customer__cust_code', 'customer__cust_name', 'plant__plant_name', 'item__item_description',
                'dept__dept_id', 'order_value', 'vf_order_type', 'item__item_code')
            
            orders = DataPermissionFilterForOrderData(orders,product_permissions,location_permissions,is_admin)
            logger.info('Filtered the order data based on the permissions of the user')

            if filter_data:
                orders = filter_order_data_by_params(orders, filter_data)

            query = Q()
            for order in orders:
                query |= Q(order_id=order[0], line_item=order[1])

            response_data = []
            if len(orders) > 0:
                # Filter ProjectionOrderData based on the extracted order_ids
                order_related_item_codes = ProjectionOrderDetails.objects.filter(query).values_list('item_code', flat=True).distinct()
                item_codes = list(set(order_related_item_codes))
                logger.info("Fetched Item codes related to orders")

                # Query BOMHeader to find bom_srl_no where parent_item_code matches item_code
                # bom_entries = BOMHeader.objects.filter(parent_item_code__in=item_codes).values('parent_item_code', 'bom_srl_no')
                # item_code_to_bom_srl_no = {entry['parent_item_code']: entry['bom_srl_no'] for entry in bom_entries}
                # logger.info("Fetched BOM entries")

                # # Fetch component_item_code from BOMDetail table based on bom_srl_no
                # bom_details = BOMDetail.objects.filter(bom_srl_no__in=item_code_to_bom_srl_no.values()).values('bom_srl_no_id', 'component_item_code')
                # bom_srl_no_to_component_item_code = {}
                # for detail in bom_details:
                #     bom_srl_no_to_component_item_code.setdefault(detail['bom_srl_no_id'], []).append(detail['component_item_code'])
                # logger.info("Fetched BOM details")

                # #Create a list to store component_item_codes not present in BOMHeader table
                # final_component_item_codes = self.find_component_item_codes(bom_srl_no_to_component_item_code)
                # logger.info("Fetched Final component item codes")
                
                leaf_item_codes = fetch_leaf_nodes(item_codes)
                logger.info('fetched the leaf item codes for the parent items')
                # Fetch order_ids from CalculateBOMRequirement table based on final_component_item_codes
                order_id_mapping = CalculateBOMRequirement.objects.filter(query,component_item_code__in=leaf_item_codes).values('component_item_code', 'order_id','line_item')
                component_to_order_map = {}
                for entry in order_id_mapping:
                    component_to_order_map.setdefault(entry['component_item_code'], []).append((entry['order_id'], entry['line_item']))
                logger.info("Fetched Component to order map data")

                # fetch children(order) related details
                all_order_ids = {(order_id, line_id) for order_ids in component_to_order_map.values() for order_id, line_id in order_ids}
                # unique_order_ids = {order_id for order_id, line_id in all_order_ids}
                
                mto_orderdata_map = {(mo['order_id'], mo['line_id']): mo for mo in OrderData.objects.filter(order_id__in=[order_id for order_id, line_id in all_order_ids],
                                    line_id__in=[line_id for order_id, line_id in all_order_ids]).values('order_id', 'line_id','color', 'due_date', 'actual_released_date', 'bpp' , 'plant__plant_name')}
                
                # tuple_order_ids, tuple_line_item_ids = zip(*all_order_ids) 

                # Step 1 and 2: Fetch projection order IDs associated with the given order ID and line ID directly
                projection_order_plant_codes = ProjectionOrderDetails.objects.filter(
                    query
                ).values_list(
                    'order_plant_code', flat=True
                )

                # Directly fetch the order_ids from ProjectionOrder using distinct order_plant_codes in a single query
                projection_order_ids = ProjectionOrder.objects.filter(
                    order_plant_code__in=projection_order_plant_codes
                ).values_list('order_id', flat=True).distinct()

                projection_order_map = {po['order_id']: po for po in ProjectionOrder.objects.filter(order_id__in=projection_order_ids).values('order_id', 'cust_name', 'cust_code')}
                
                all_component_allocations = BatchwiseComponentAllocation.objects.filter(
                    query
                    ,item_code__in=leaf_item_codes,order_qty__gt = 0).values('order_id', 'item_code', 'line_item', 'order_qty', 'stock_on_hand', 'stock_in_qc', 'stock_in_transit', 'order_remaining','srl_no','plant_code')
                
                logger.info("Fetched Batchwise Component Allocations data")

                component_allocation_map = {}
                for allocation in all_component_allocations:
                    component_allocation_map.setdefault((allocation['order_id'], allocation['line_item'], allocation['item_code']), []).append(allocation)
                logger.info("Fetched Component allocation map details")

                pending_orders_map = {po['item_code']: po['order_qty'] for po in PendingOrder.objects.filter(item_code__in=leaf_item_codes, type="Purchase").values('item_code', 'order_qty')}
                item_master_map = {item['item_code']: item['item_description'] for item in ItemMaster.objects.filter(item_code__in=leaf_item_codes).values('item_code', 'item_description')}
                bomdetail_map = {bd['component_item_code']: bd['component_uom'] for bd in BOMDetail.objects.filter(component_item_code__in=leaf_item_codes).values('component_item_code', 'component_uom')}
                logger.info("Fetched maps for pending orders, Item master, and BOM details")

                for component_item_code, order_ids in component_to_order_map.items():
                    description = item_master_map.get(component_item_code)
                    component_detail = bomdetail_map.get(component_item_code)
                    total_pending_order_qty = pending_orders_map.get(component_item_code, 0)
                    rm_object = {
                        "cp": [],
                        "rm": component_item_code,
                        "rmd": description if description else '',
                        "nooi": 0,
                        "uom": component_detail if component_detail else '',
                        "req": 0,
                        "gap": 0,
                        "ppo": total_pending_order_qty,
                        "eas": 0,
                        "children": []
                    }

                    (rm_object, total_oq, total_soh, total_siqc, total_sit, color_count) = self.process_order_data(order_ids, component_item_code, rm_object, mto_orderdata_map, projection_order_map, component_allocation_map)

                    rm_object["req"] = total_oq if total_oq else 0
                    rm_object["soh"] = total_soh if total_soh else 0
                    rm_object["siqc"] = total_siqc if total_siqc else 0
                    rm_object["sit"] = total_sit if total_sit else 0
                    rm_object["tsfs"] = total_soh if total_soh else 0
                    rm_object['gap'] = rm_object['req'] - rm_object['soh'] - rm_object['siqc'] - rm_object['sit']

                    total_orders = sum(color_count.values())
                    if total_orders > 0:
                        color_percentages = {color: round((count / total_orders) * 100) for color, count in color_count.items()}
                    else:
                        color_percentages = {color: 0 for color in color_count}

                    rm_object["cp"] = [color_percentages]
                    
                    if completely_available_param and (rm_object['req'] - rm_object['soh'] - rm_object['siqc'] - rm_object['sit']) == 0:
                        response_data.append(rm_object)
                    else:
                        if not completely_available_param and (rm_object['req'] - rm_object['soh'] - rm_object['siqc'] - rm_object['sit']) != 0:
                            response_data.append(rm_object)
                logger.info("Procurement report data prepared successfully")

            response_data.sort(key=sort_color_priority)
            logger.info("Sorting the response data based on color priority")

            if export_param:
                if report_name and headers:
                    return CustomExcelExport(
                        response_data,
                        report_name,
                        headers,
                        isGrouped=True,
                        isChildren=isChildren,
                        child_element=eChildName.children.value,
                        name_of_report_parent=eReportName.proc_planning.value,
                        name_of_report_child=eReportName.proc_planning_child.value
                    )
                else:
                    return api_response(msg=f'report name or header is not provided', status_code=status.HTTP_400_BAD_REQUEST)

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

        unique_order_ids = set()
        for order in order_ids:
            mto_orderdata = mto_orderdata_map.get(order)
            order_details = projection_order_map.get(order[0])
            key_tuple = (*order, component_item_code)
            allocation_data_list = component_allocation_map.get(key_tuple, [])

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

                unique_order_ids.add((allocation_data['order_id'], allocation_data['line_item']))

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
                    "on": allocation_data['order_id'],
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
                    "sno": allocation_data['srl_no'],
                    "pn" : mto_orderdata['plant__plant_name'] if mto_orderdata else ''
                })

        rm_object["nooi"] = len(unique_order_ids)
        return rm_object, total_oq, total_soh, total_siqc, total_sit, color_count


# Patch API to update simulated quantity
class BatchwiseComponentAllocationUpdateAtSimulationView(APIView):
    serializer_class = BatchwiseComponentAllocationSerializer
    
    @swagger_auto_schema(
        operation_description="Update the simulated quantity for batchwise component allocations",
        request_body=openapi.Schema(
            type=openapi.TYPE_ARRAY,
            items=openapi.Schema(
                type=openapi.TYPE_OBJECT,
                properties={
                    'sno': openapi.Schema(type=openapi.TYPE_INTEGER, description='Serial number'),
                    'on': openapi.Schema(type=openapi.TYPE_STRING, description='Order ID'),
                    'lid': openapi.Schema(type=openapi.TYPE_STRING, description='Line item'),
                    'item': openapi.Schema(type=openapi.TYPE_STRING, description='Item code'),
                    'easa': openapi.Schema(type=openapi.TYPE_INTEGER, description='Simulated quantity')
                },
                required=['sno', 'on', 'lid', 'item', 'easa']
            )
        ),
        responses={
            200: openapi.Response(description='All found records updated successfully'),
            400: openapi.Response(description='Some records were not found')
        }
    )
    def patch(self, request, *args, **kwargs):
        try:
            serializer = self.serializer_class(data=request.data.get('data'), many=True)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data

            # Create a queryset for filtering based on the unique constraints
            query = Q()
            for item in data:
                query |= Q(srl_no=item['sno'], order_id=item['on'], line_item=item['lid'], item_code=item['item'])

            # Fetch relevant objects and directly create a dictionary
            allocations_dict = {
                (allocation.srl_no, allocation.order_id, allocation.line_item, allocation.item_code): allocation
                for allocation in BatchwiseComponentAllocation.objects.filter(query)
            }
            logger.info('Fetched records and created dictionary')
            
            allocations_to_update = []
            for item in data:
                key = (item['sno'], item['on'], item['lid'], item['item'])
                allocation = allocations_dict.get(key)
                if allocation:
                    allocation.simulated_qty = item['easa']
                    allocations_to_update.append(allocation)

            BatchwiseComponentAllocation.objects.bulk_update(allocations_to_update, ['simulated_qty'])
            logger.info('All records updated successfully')
            return api_response(msg='All records updated successfully', status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f'Error occurred: {e}')
            return api_response(msg=f'Error occurred: {e}', status_code=status.HTTP_400_BAD_REQUEST)

# Get API to fetch Prod Data After Simulation
class GetProdDataAfterSimulationView(APIView):
    pagination_class = CustomPagination

    @swagger_auto_schema(
        manual_parameters=[
            openapi.Parameter(
                'releaseDate',
                openapi.IN_QUERY,
                description="Pass the release date",
                type=openapi.TYPE_STRING,
                
            ),
            openapi.Parameter(
                'eas',
                openapi.IN_QUERY,
                description="Pass the release date",
                type=openapi.TYPE_INTEGER,
                
            ),
        ],
        responses={200: 'Success', 404: 'Not Found'}
    )
    def get(self, request, format=None):
        try:
            release_date = request.GET.get('releaseDate')
            eas_flag = request.GET.get('eas')
            eas_data_param = bool(int(eas_flag)) if eas_flag else None
            logger.info(f"Received GET request with releaseDate: {release_date}")

            if not release_date:
                logger.error("releaseDate parameter is required")
                return api_response(error="releaseDate parameter is required", status_code=status.HTTP_400_BAD_REQUEST)

            orders = OrderData.objects.filter(actual_released_date__lte=release_date).values('order_id', 'line_id','color', 'actual_released_date','due_date')
            order_ids = [order['order_id'] for order in orders]
            line_ids = [order['line_id'] for order in orders]
            distinct_order_ids = set(order_ids)
            distinct_line_ids = set(line_ids)
            logger.info("Fetched no of orders")

            # Step 1 and 2: Fetch projection order IDs associated with the given order ID and line ID directly
            projection_order_plant_codes = ProjectionOrderDetails.objects.filter(
                order_id__in=distinct_order_ids,
                line_item__in=distinct_line_ids
            ).values_list(
                'order_plant_code', flat=True
            )

            # Directly fetch the order_ids from ProjectionOrder using distinct order_plant_codes in a single query
            projection_order_ids = ProjectionOrder.objects.filter(
                order_plant_code__in=projection_order_plant_codes
            ).values_list('order_id', flat=True).distinct()

            projection_orders = ProjectionOrder.objects.filter(order_id__in=projection_order_ids).prefetch_related('projection_order_code').values(
                'order_id', 'cust_code', 'cust_name', 'order_date', 
                'projection_order_code__line_item', 'projection_order_code__item_code', 'projection_order_code__balance_order_qty'
            )
            
            projection_order_dict = {(po['order_id'], po['projection_order_code__line_item']): po for po in projection_orders}
            logger.info("Fetched projection orders")

            # Call the common function to fetch leaf nodes
            leaf_item_codes = fetch_leaf_nodes()

            # Fetch data from BatchwiseComponentAllocation
            batchwise_component_allocations = BatchwiseComponentAllocation.objects.filter(
                order_id__in=order_ids,
                line_item__in=[po['projection_order_code__line_item'] for po in projection_orders]
            ).values('order_id', 'line_item', 'item_code', 'order_qty','simulated_qty','stock_on_hand','stock_in_qc','stock_in_transit','parent_code')
            logger.info("Fetched Batchwise Component Allocations data")
            
            # Organize BatchwiseComponentAllocation data by order_id and line_item
            allocation_dict = {}
            for allocation in batchwise_component_allocations:
                allocation_key = (allocation['order_id'], allocation['line_item'])
                if allocation['item_code'] in leaf_item_codes:
                    if allocation_key not in allocation_dict:
                        allocation_dict[allocation_key] = []
                    allocation_dict[allocation_key].append({
                        "rm": allocation['item_code'],
                        "rmqty": allocation['order_qty'],
                        "rmall": allocation['stock_on_hand'] + allocation['stock_in_qc'] + allocation['stock_in_transit'] + allocation['simulated_qty'],
                        "eas": allocation['simulated_qty'] or 0
                    })

            # Fetch data from BatchwiseOrderAllocation
            batchwise_order_allocations = BatchwiseOrderAllocation.objects.filter(
                order_id__in=order_ids,
                line_item__in=[po['projection_order_code__line_item'] for po in projection_orders],
                item_code__in=[po['projection_order_code__item_code'] for po in projection_orders]
            ).values('order_id', 'line_item','item_code', 'stock_on_hand','stock_in_qc','stock_in_transit')
            logger.info("Fetched Batchwise Order Allocations data")

            # Organize BatchwiseOrderAllocation data by order_id item_code and item_code
            kbs_dict = {}
            for allocation in batchwise_order_allocations:
                kbs_key = (allocation['order_id'], allocation['line_item'], allocation['item_code'])
                kbs_value = allocation['stock_on_hand'] + allocation['stock_in_qc'] + allocation['stock_in_transit']
                kbs_dict[kbs_key] = kbs_value
            
            # Fetch item descriptions from ItemMaster
            all_item_codes = set([po['projection_order_code__item_code'] for po in projection_orders])
            all_item_codes.update(leaf_item_codes)
            item_descriptions = {item['item_code']: item['item_description'] for item in ItemMaster.objects.filter(item_code__in=all_item_codes).values('item_code', 'item_description')}
            logger.info("Fetched SKU descriptions from ItemMaster")

            # Fetch data from EcoStock
            eco_stock_data = EcoStock.objects.filter(
                item_code__in=leaf_item_codes,
                type__in=['StockInHand', 'StockInQC', 'StockInTransit']
            ).values('item_code').annotate(total_qty=Sum('quantity'))
            logger.info("Fetched EcoStock data")

            eco_stock_dict = {es['item_code']: es['total_qty'] for es in eco_stock_data}

            # Fetch all necessary BOMDetail objects in a single query
            bom_details = BOMDetail.objects.filter(component_item_code__in=leaf_item_codes).values(
                'component_item_code', 'bom_srl_no__parent_item_code', 'component_qty'
            )
            logger.info("Fetched BOMDetail data")

            bom_detail_dict = {}
            for detail in bom_details:
                key = (detail['component_item_code'], detail['bom_srl_no__parent_item_code'])
                bom_detail_dict[key] = detail['component_qty']

            data = []
            for order in orders:
                order_id = order["order_id"]
                line_id = order["line_id"]
                projection_order = projection_order_dict.get((order_id, line_id), {})
                if not projection_order:
                    continue # Skip if projection_order is empty
                kbs_key = (order_id, line_id, projection_order.get("projection_order_code__item_code"))
                kbs_value = kbs_dict.get(kbs_key, 0)

                batch_size = get_item_batchsize(projection_order.get("projection_order_code__item_code"))
                batch_size_value = 0
                batch_size_value = batch_size.get(projection_order.get("projection_order_code__item_code"),1)

                if not eas_data_param:
                    childrens = allocation_dict.get((order_id, projection_order.get("projection_order_code__line_item")), [])
                    eas = True
                    if childrens:
                        for child in childrens:
                            eas_value = child['eas']
                            if eas_value == 0 and child['rmall'] != child['rmqty']:
                                eas = False
                        if not eas:
                            continue
                    if not childrens:
                        continue

                combined_data = {
                    "cp": order["color"],
                    "oli": projection_order.get("projection_order_code__line_item"),
                    "on": order_id,
                    "item": projection_order.get("projection_order_code__item_code"),
                    "id": item_descriptions.get(projection_order.get("projection_order_code__item_code"), ""),
                    "oq": projection_order.get("projection_order_code__balance_order_qty"),
                    "bs": batch_size_value,
                    "kbs": kbs_dict.get(kbs_key, 0),
                    "fka": 0,
                    "cn": projection_order.get("cust_name"),
                    "cc": projection_order.get("cust_code"),
                    "od": projection_order.get("order_date"),
                    "odd": order['due_date'],
                    "ord": order["actual_released_date"],
                    "children": allocation_dict.get((order_id, projection_order.get("projection_order_code__line_item")), [])
                }
                data.append(combined_data)
            
            # Now perform the batch size calculations
            logger.info("Performing batch size calculations")
            for combined_data in data:
                order_id = combined_data["on"]
                line_id = combined_data["oli"]
                projection_order = projection_order_dict.get((order_id, line_id), {})
                # Calculate batch size
                children_data = allocation_dict.get((order_id, projection_order.get("projection_order_code__line_item")), [])
                if not children_data:
                    continue  # Skip if projection_order is empty or line_item is empt
                adjusted_rmall_values = [(child['rmall'] - child['eas'], child['rm'], child['rmall']) for child in children_data]
                bs_value, min_rm, min_rmall = min(adjusted_rmall_values, key=lambda x: x[0])

                # Find parent_code based on min_rm_item_code
                parent_code = next((allocation['parent_code'] for allocation in batchwise_component_allocations if allocation['item_code'] == min_rm and allocation['order_id'] == order_id), None)

                # Fetch component_qty from bom_detail_dict and calculate fka_value
                component_qty = bom_detail_dict.get((min_rm, parent_code))
                fka_value = round(min_rmall / component_qty, 2) if component_qty else 0

                combined_data["fka"] = fka_value

                for child in combined_data["children"]:
                    if combined_data["fka"] == 0:
                        child["clr"] = "Red"
                    elif combined_data["fka"] > 0 and combined_data["fka"] == combined_data["bs"]:
                        child["clr"] = "Green"

                    child["rmd"] = item_descriptions.get(child["rm"], "")
                    child["rma"] = eco_stock_dict.get(child["rm"], 0)
                    
            # Define the custom sorting order based on colors
            color_order = {"Black": 0,"Red": 1,"Yellow": 2,"Green": 3,"White": 4,"Blue": 5}

            # Sort the data based on the 'cp' (color) field
            data.sort(key=lambda x: color_order.get(x["cp"], float('inf')))
            
            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(data, request)

            logger.info("Returning the paginated response")
            return paginator.get_paginated_response(paginated_response_data, msg="Data fetched successfully", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred: {str(e)}")
            return api_response(error=f"Object does not exist: {str(e)}", status_code=status.HTTP_400_BAD_REQUEST)


# Open SO Summary Data for Material Coverage Page
class GetOpenSOSummaryDataView(APIView):
    @swagger_auto_schema(
        operation_description="Retrieve summary data for open orders"
    )

    def get(self, request): 
        return self.openSOSummaryData(request) 

    def put(self,request): 
        return self.openSOSummaryData(request,method = 'PUT') 

    def openSOSummaryData(self, request, format=None, method = 'GET'):
        try:
            if method == 'PUT':
                filter_data = request.data
            else:
                filter_data = None
            data = request.data
            product_permissions,location_permissions,is_admin = GetUserDetails(data)
            logger.info('Permission data is fetched from the payload')
            # from ccr_id all params are required for filter api
            orders = OrderData.objects.exclude(color__isnull=True).values('order_id', 'line_id','color', 'customer','order_value','due_date',
                'ccr__ccr_id', 'customer__cust_code', 'customer__cust_name', 'plant__plant_name', 'item__item_description', 'dept__dept_id', 
                'vf_order_type', 'item__item_code')

            orders = DataPermissionFilterForOrderData(orders,product_permissions,location_permissions,is_admin)
            logger.info('Filtered the order data based on the permissions of the user')
            
            if filter_data:
                orders = filter_order_data_by_params(orders, filter_data)
            
            query = Q()
            for order in orders:
                query |= Q(order_id=order['order_id'], line_item=order['line_id'])

            orders_df = pd.DataFrame(list(orders), columns =[
                'order_id', 'line_id','color', 'customer','order_value','due_date',
                'ccr__ccr_id', 'customer__cust_code', 'customer__cust_name', 'plant__plant_name', 'item__item_description', 'dept__dept_id', 
                'vf_order_type', 'item__item_code'
            ])
            logger.info("Fetched no of orders")


            # Step 1 and 2: Fetch projection order IDs associated with the given order ID and line ID directly
            projection_order_plant_codes = ProjectionOrderDetails.objects.filter(
                query
            ).values_list(
                'order_plant_code', flat=True
            )

            # Directly fetch the order_ids from ProjectionOrder using distinct order_plant_codes in a single query
            projection_order_ids = ProjectionOrder.objects.filter(
                order_plant_code__in=projection_order_plant_codes
            ).values_list('order_id', flat=True).distinct()

            projection_orders = ProjectionOrder.objects.filter(order_id__in=projection_order_ids).prefetch_related('projection_order_code').values(
                'order_id','projection_order_code__line_item', 'projection_order_code__item_code', 'projection_order_code__balance_order_qty', 'plant_code' , 'projection_order_code__quantity'
                ,'projection_order_code__dispatch_quantity')
            logger.info("Fetched projection orders")

            projection_order_df = pd.DataFrame(list(projection_orders) , columns = [
                'order_id', 'cust_code', 'cust_name', 'order_date', 'plant_code',
                'projection_order_code__line_item', 'projection_order_code__item_code', 'projection_order_code__balance_order_qty' , 'projection_order_code__quantity' , 'projection_order_code__dispatch_quantity'
            ])
            # Call the common function to fetch leaf nodes
            leaf_item_codes = fetch_leaf_nodes()

            # Fetch data from BatchwiseComponentAllocation
            batchwise_component_allocations = BatchwiseComponentAllocation.objects.filter(
                query , item_code__in = leaf_item_codes
            ).values('order_id', 'line_item', 'item_code','order_remaining','order_qty')
            logger.info("Fetched Batchwise Component Allocations data")

            batchwise_component_allocations_df = pd.DataFrame(list(batchwise_component_allocations), columns = [
                'order_id', 'line_item', 'item_code','order_remaining','order_qty'
            ])

            batchwise_component_allocations_df = batchwise_component_allocations_df[batchwise_component_allocations_df['item_code'].isin(leaf_item_codes)]

            allocation_data = batchwise_component_allocations_df.groupby(['order_id','line_item']).agg({
                "order_qty" : "sum",
                "order_remaining" : "sum"
            }).rename(columns  ={ 
                "order_qty" : "order_qty_sum",
                "order_remaining" : "order_remaining_sum"
            })
            
            logger.info("Processing orders for color and kit determination.")

            kit_allocation_data = None
            kit_allocation_data = {}

            batchwise_allocation_flag = is_batchwise_allocation()
            projection_order_df.rename(columns = {'order_id': 'order_id_po'} , inplace= True)
            orders_df = orders_df.merge(projection_order_df , how = 'left' , left_on = ['order_id','line_id'] , right_on=['order_id_po','projection_order_code__line_item'], suffixes=('','_po'))
            orders_df = orders_df[orders_df['order_id_po'].notna()]
            orders_df['actual_order_quantity'] = np.maximum(orders_df['projection_order_code__quantity'].fillna(0) - orders_df['projection_order_code__dispatch_quantity'].fillna(0) , 0)

            kit_choices = ['NK','FK','PK']

            if batchwise_allocation_flag:
                orders_df = orders_df.merge(allocation_data , how = 'left' , left_on = ['order_id','line_id'] , right_on=['order_id','line_item'] , suffixes=('','_batchwise'))
                kit_conditions = [(orders_df['order_qty_sum'] == orders_df['order_remaining_sum']) , (orders_df['order_remaining_sum'] == 0 ), (orders_df['order_qty_sum'] > orders_df['order_remaining_sum']) & (orders_df['order_remaining_sum'] > 0)]
            else:
                kit_allocation_data = KitAllocation.objects.filter(query).values('order_id', 'line_item', 'plant_code', 'bom_level', 'no_of_kits')
                kit_allocation_data_df = pd.DataFrame(list(kit_allocation_data))
                orders_df['bom_level'] = 0
                orders_df = orders_df.merge(kit_allocation_data_df, left_on=['order_id','line_id','plant_code','bom_level'], right_on=['order_id','line_item','plant_code','bom_level'], how = 'left' , suffixes=('','_kit'))
                orders_df.loc[orders_df['no_of_kits'].isna(),'no_of_kits']  = 0 
                kit_conditions = [(orders_df['no_of_kits'] == 0),(orders_df['actual_order_quantity'] == orders_df['no_of_kits']) , (orders_df['actual_order_quantity'] > orders_df['no_of_kits']) & (orders_df['no_of_kits'] != 0) ]

            orders_df['kit_status'] = np.select(kit_conditions , kit_choices , default='')
            orders_df = orders_df.astype(object).where(pd.notna(orders_df), None)
            orders_df.loc[orders_df["order_value"].isna(),'order_value'] = 0
            data_with_color_kit = orders_df[~orders_df['color'].isin(["Blue", "White"])]
            other_orders = orders_df[orders_df['color'].isin(["Blue", "White"])]

            columns_map = {
                "order_id" : "on",
                "line_id" :"li",
                "due_date" : "due_date",
                "cust_code" : "cust_code",
                "order_value" : "order_value",
                "kit_status" : "kit",
                "color" : "col"
            }

            data_with_color_kit = data_with_color_kit.rename(columns = columns_map)[columns_map.values()]
            other_orders = other_orders.rename(columns = columns_map)[columns_map.values()]
            
            #For orders having color Yellow, Red, Green, Black
            logger.info("Summarizing data for orders with colors Yellow, Red, Green, Black.")
            summary_data = self.process_summary_data(data_with_color_kit)
            #Orders having color Blue and White
            logger.info("Processing orders with colors Blue and White.")
            reports = ReportConfiguration.objects.filter(Q(colors__icontains='White') & Q(colors__icontains='Blue'))
            other_orders_grouped = self.process_grouped_data(other_orders, reports)
            final_data  = pd.concat([summary_data , other_orders_grouped], ignore_index=True)
            final_data  = final_data.to_dict(orient = 'records')
            logger.info("All records fetched successfully")
            return api_response(msg='All records fetched successfully', data = final_data, status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred: {str(e)}")
            return api_response(error=f"Object does not exist: {str(e)}", status_code=status.HTTP_400_BAD_REQUEST)
        
    #For orders having color Yellow, Red, Green, Black
    def process_summary_data(self , data_with_color_kit):
        colors = ["Green", "Red", "Black", "Yellow"]
        kits = ["PK", "NK", "FK"]
        all_combinations = pd.DataFrame(list(itertools.product(colors, kits)), columns=["col", "kit"])
        summary_data_partition = data_with_color_kit.groupby(['col','kit']).agg({
            "on" : "count",
            "cust_code" : pd.Series.nunique,
            "order_value" : "sum"
        }).rename(columns = {
            "on" : "ordcnt",
            "cust_code" : "custcnt",
            "order_value" : "ordval"
        })
        summary_data_partition = all_combinations.merge(summary_data_partition, on=["col", "kit"], how="left")
        summary_data_partition[["ordcnt", "custcnt", "ordval"]] = summary_data_partition[["ordcnt", "custcnt", "ordval"]].fillna(0)
        summary_data_partition["bkt"] = 0 
        summary_data_partition["S"] = 0
        summary_data_partition["E"] = 0 
        return summary_data_partition

    def process_grouped_data(self , other_orders , reports):
        today = timezone.now().date()
        colors = ["Blue", "White"]
        kits = ["PK", "NK", "FK"]
        other_orders = other_orders[~other_orders['due_date'].isna()]
        other_orders['due_date'] = pd.to_datetime(other_orders['due_date'])
        other_orders['date_difference'] = (other_orders['due_date'] - pd.to_datetime(today)).dt.days
        other_orders["bkt"] = 0 
        other_orders["S"] = 0
        other_orders["E"] = 0 
        for report in reports:
            report_condition = [(other_orders['date_difference'] >= report.start) & (other_orders['date_differnece'] <= report.end)]
            other_orders[report_condition , 'bkt'] = report.flag
            other_orders[report_condition , 'S'] = report.start
            other_orders[report_condition , 'E'] = report.end
        
        grouped  = other_orders.groupby(['col','kit','bkt','S','E']).agg({
            "on" : "count",
            "cust_code" : pd.Series.nunique,
            "order_value" : "sum"
        }).rename(columns = {
            "on" : "ordcnt",
            "cust_code" : "custcnt",
            "order_value" : "ordval"
        })
        report_keys = [(r.flag, r.start, r.end) for r in reports]
        all_combinations = pd.DataFrame(
            [(col, kit, flag, start, end) for (col, kit, (flag, start, end)) in itertools.product(colors, kits, report_keys)],
            columns=["col", "kit", "bkt", "S", "E"]
        )

        # Step 5: Merge and fill missing with zeros
        other_orders_grouped = pd.merge(all_combinations, grouped, on=["col", "kit", "bkt", "S", "E"], how="left")
        other_orders_grouped[["ordcnt", "custcnt", "ordval"]] = other_orders_grouped[["ordcnt", "custcnt", "ordval"]].fillna(0).astype(int)
        return other_orders_grouped

    #Orders having color Blue and White
    
             
    # def openSOSummaryData_old(self, request, format=None, method = 'GET'):
    #     try:
    #         if method == 'PUT':
    #             filter_data = request.data
    #         else:
    #             filter_data = None
    #         data = request.data
    #         product_permissions,location_permissions,is_admin = GetUserDetails(data)
    #         logger.info('Permission data is fetched from the payload')
    #         # from ccr_id all params are required for filter api
    #         orders = OrderData.objects.exclude(color__isnull=True).values('order_id', 'line_id','color', 'customer','order_value','due_date',
    #             'ccr__ccr_id', 'customer__cust_code', 'customer__cust_name', 'plant__plant_name', 'item__item_description', 'dept__dept_id', 
    #             'vf_order_type', 'item__item_code')

    #         orders = DataPermissionFilterForOrderData(orders,product_permissions,location_permissions,is_admin)
    #         logger.info('Filtered the order data based on the permissions of the user')
            
    #         order_ids = [order['order_id'] for order in orders]
    #         line_ids = [order['line_id'] for order in orders]
    #         # distinct_order_ids = set(order_ids)
    #         # distinct_line_ids = set(line_ids)
    #         if filter_data:
    #             orders = filter_order_data_by_params(orders, filter_data)
            
    #         query = Q()
    #         for order in orders:
    #             query |= Q(order_id=order['order_id'], line_item=order['line_id'])

    #         logger.info("Fetched no of orders")


    #         # Step 1 and 2: Fetch projection order IDs associated with the given order ID and line ID directly
    #         projection_order_plant_codes = ProjectionOrderDetails.objects.filter(
    #             query
    #         ).values_list(
    #             'order_plant_code', flat=True
    #         )

    #         # Directly fetch the order_ids from ProjectionOrder using distinct order_plant_codes in a single query
    #         projection_order_ids = ProjectionOrder.objects.filter(
    #             order_plant_code__in=projection_order_plant_codes
    #         ).values_list('order_id', flat=True).distinct()

    #         projection_orders = ProjectionOrder.objects.filter(order_id__in=projection_order_ids).prefetch_related('projection_order_code').values(
    #             'order_id','projection_order_code__line_item', 'projection_order_code__item_code', 'projection_order_code__balance_order_qty', 'plant_code' , 'projection_order_code__quantity'
    #             ,'projection_order_code__dispatch_quantity')
    #         projection_order_dict = {(po['order_id'], po['projection_order_code__line_item']): po for po in projection_orders}
    #         logger.info("Fetched projection orders")

    #         # Call the common function to fetch leaf nodes
    #         leaf_item_codes = fetch_leaf_nodes()

    #         # Fetch data from BatchwiseComponentAllocation
    #         batchwise_component_allocations = BatchwiseComponentAllocation.objects.filter(
    #             query
    #         ).values('order_id', 'line_item', 'item_code','order_remaining','order_qty')
    #         logger.info("Fetched Batchwise Component Allocations data")

    #         allocation_dict = {}
    #         for allocation in batchwise_component_allocations:
    #             allocation_key = (allocation['order_id'], allocation['line_item'])
    #             if allocation['item_code'] in leaf_item_codes:
    #                 if allocation_key not in allocation_dict:
    #                     allocation_dict[allocation_key] = []
    #                 allocation_dict[allocation_key].append({
    #                     "rm": allocation['item_code'],
    #                     "order_qty": allocation['order_qty'],
    #                     "order_remaining": allocation['order_remaining'],
    #                 })
            
    #         logger.info("Processing orders for color and kit determination.")

    #         kit_allocation_data = None
    #         kit_allocation_data = {}
    #         if not is_batchwise_allocation():
    #             kit_allocation_data = get_kit_allocation_data(query)
    #         logger.info("Fetched kit allocation details")
            
    #         data_with_color_kit = []
    #         other_orders = []
    #         for order in orders:
    #             order_id = order["order_id"]
    #             line_id = order["line_id"]
    #             projection_order = projection_order_dict.get((order_id, line_id), {})
    #             if projection_order:
    #                 actual_order_quantity = max((projection_order.get("projection_order_code__quantity") or 0) - (projection_order.get("projection_order_code__dispatch_quantity") or 0),0)
    #             else:
    #                 actual_order_quantity = 0 
    #             if is_batchwise_allocation():
    #                 line_item = allocation_dict.get((order_id, projection_order.get("projection_order_code__line_item")), [])

    #                 if not projection_order or not line_item:
    #                     continue  # Skip if projection_order is empty or line_item is empt

    #                 # Calculate cumulative order quantities and remaining quantities
    #                 cum_ord_qty = sum(child['order_qty'] for child in line_item)
    #                 cum_rem_qty = sum(child['order_remaining'] for child in line_item)

    #                 # Determine the value for "kit"
    #                 if cum_ord_qty == cum_rem_qty:
    #                     kit_status = "NK"
    #                 elif cum_rem_qty == 0:
    #                     kit_status = "FK"
    #                 elif (cum_rem_qty > 0) and (cum_rem_qty < cum_ord_qty):
    #                     kit_status = "PK"
    #             else:
    #                 if not projection_order:
    #                     continue  # Skip if projection_order is empty or line_item is empt
    #                 order_fullkit_value = None
    #                 if kit_allocation_data:
    #                     order_fullkit_value = get_order_fullkit_value(kit_allocation_data,order_id,line_id,projection_order.get("plant_code"))
    #                     if order_fullkit_value is not None:
    #                         if order_fullkit_value == actual_order_quantity:
    #                             kit_status = "FK"
    #                         elif order_fullkit_value < actual_order_quantity and order_fullkit_value != 0:
    #                             kit_status = "PK"
    #                         elif order_fullkit_value == 0:
    #                             kit_status = "NK"
    #                     else:
    #                         continue

    #             # childrens = allocation_dict.get((order_id, projection_order.get("projection_order_code__line_item")), [])
    #             # if kit_status == "PK":
    #             #     if childrens:
    #             #         for data in childrens:
    #             #             if data.get('order_remaining') == 0 and data.get('order_qty')!=0:
    #             #                 kit_status = "NK"
    #             combined_data = {
    #                 "on": order_id,
    #                 "li": line_id,
    #                 "col": order["color"],
    #                 "due_date": order["due_date"],
    #                 "cust_code": order["customer"],
    #                 "order_value": int(0 if order["order_value"] is None else order["order_value"]),
    #                 "kit": kit_status,
    #             }

    #             if order["color"] not in ["Blue", "White"]:
    #                 data_with_color_kit.append(combined_data)
    #             else:
    #                 other_orders.append(combined_data)

    #         #For orders having color Yellow, Red, Green, Black
    #         logger.info("Summarizing data for orders with colors Yellow, Red, Green, Black.")
    #         summary_data = self.process_summary_data(data_with_color_kit)
    #         #Orders having color Blue and White
    #         logger.info("Processing orders with colors Blue and White.")
    #         reports = ReportConfiguration.objects.filter(Q(colors__icontains='White') & Q(colors__icontains='Blue'))
    #         other_orders_grouped = self.process_grouped_data(other_orders, reports)

    #         final_response = []
    #         final_response = [
    #             {**value, "custcnt": len(value["custcnt"])} for value in summary_data.values()
    #         ]

    #         final_response.extend([
    #             {**value, "custcnt": len(value["custcnt"])} for value in other_orders_grouped.values()
    #         ])

    #         logger.info("All records fetched successfully")
    #         return api_response(msg='All records fetched successfully', data = final_response, status_code=status.HTTP_200_OK)
    #     except Exception as e:
    #         logger.error(f"Exception occurred: {str(e)}")
    #         return api_response(error=f"Object does not exist: {str(e)}", status_code=status.HTTP_400_BAD_REQUEST)

    # def process_summary_data_old(self, data_with_color_kit):
    #     summary_data = {}
    #     colors = ["Green", "Red", "Black", "Yellow"]
    #     kits = ["PK", "NK", "FK"]

    #     for item in data_with_color_kit:
    #         color_kit_key = (item["col"], item["kit"])

    #         if color_kit_key not in summary_data:
    #             summary_data[color_kit_key] = {
    #                 "col": item["col"],
    #                 "kit": item["kit"],
    #                 "ordcnt": 0,
    #                 "custcnt": set(),
    #                 "ordval": 0,
    #                 "bkt": 0,
    #                 "S": 0,
    #                 "E": 0,
    #             }
    #         summary_data[color_kit_key]["ordcnt"] += 1
    #         if item["cust_code"] is not None:
    #             summary_data[color_kit_key]["custcnt"].add(item["cust_code"])
    #         summary_data[color_kit_key]["ordval"] += item["order_value"]

    #     #Add all color-kit combinations are present
    #     for color in colors:
    #         for kit in kits:
    #             color_kit_key = (color, kit)
    #             if color_kit_key not in summary_data:
    #                 summary_data[color_kit_key] = {
    #                     "col": color,
    #                     "kit": kit,
    #                     "ordcnt": 0,
    #                     "custcnt": set(),
    #                     "ordval": 0,
    #                     "bkt": 0,
    #                     "S": 0,
    #                     "E": 0,
    #                 }

    #     logger.info("Data for orders with colors Yellow, Red, Green, Black fetched successfully")
    #     return summary_data
    
    # def process_grouped_data_old(self,other_orders, reports):
    #     other_orders_grouped = {}
    #     today = timezone.now().date()
    #     colors = ["Blue", "White"]
    #     kits = ["PK", "NK", "FK"]

    #     for order in other_orders:
    #         due_date = order["due_date"]
    #         date_difference = None
    #         if due_date is not None:
    #             date_difference = (due_date - today).days
    #         valid_order = False

    #         if date_difference is not None:
    #             for report in reports:
    #                 if report.start <= date_difference <= report.end:
    #                     order["bkt"] = report.flag
    #                     order["S"] = report.start
    #                     order["E"] = report.end
    #                     valid_order = True
    #                     break

    #         if not valid_order:
    #             continue  # Skip the order if due_date does not fall within any report range

    #         group_key = (order["col"], order["kit"], order["bkt"], order["S"], order["E"])

    #         if group_key not in other_orders_grouped:
    #             other_orders_grouped[group_key] = {
    #                 "col": order["col"],
    #                 "kit": order["kit"],
    #                 "ordcnt": 0,
    #                 "custcnt": set(),
    #                 "ordval": 0,
    #                 "bkt": order["bkt"],
    #                 "S": order["S"],
    #                 "E": order["E"],
    #             }
    #         other_orders_grouped[group_key]["ordcnt"] += 1
    #         if order['cust_code'] is not None:
    #             other_orders_grouped[group_key]["custcnt"].add(order["cust_code"] )
    #         other_orders_grouped[group_key]["ordval"] += order["order_value"]

    #     # All color-kit combinations are present for Blue and White
    #     for color in colors:
    #         for kit in kits:
    #             for report in reports:
    #                 group_key = (color, kit, report.flag, report.start, report.end)
    #                 if group_key not in other_orders_grouped:
    #                     other_orders_grouped[group_key] = {
    #                         "col": color,
    #                         "kit": kit,
    #                         "ordcnt": 0,
    #                         "custcnt": set(),
    #                         "ordval": 0,
    #                         "bkt": report.flag,
    #                         "S": report.start,
    #                         "E": report.end,
    #                     }

    #     logger.info("Data for orders with colors Blue and White fetched successfully")
    #     return other_orders_grouped


# Open SO Details Data for Material Coverage Page
class GetOpenSODetailsView(APIView):
    @swagger_auto_schema(
        operation_description="Retrieve Open SO Details",
        manual_parameters=[
            openapi.Parameter('Color', openapi.IN_QUERY, description="Comma-separated list of colors", type=openapi.TYPE_STRING),
            openapi.Parameter('KitStatus', openapi.IN_QUERY, description="Status of the kit", type=openapi.TYPE_STRING),
            openapi.Parameter('S', openapi.IN_QUERY, description="Start date", type=openapi.TYPE_INTEGER),
            openapi.Parameter('E', openapi.IN_QUERY, description="End date", type=openapi.TYPE_INTEGER),
            openapi.Parameter('export', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Excel export parameters'), 
            openapi.Parameter('report_name', openapi.IN_QUERY, type=openapi.TYPE_STRING, description='report name parameter'),
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            400: "Bad Request: Error retrieving data"
        }
    )
    def put(self,request):
        return self.getOpenSoDetailsData(request,method = 'PUT')
    
    def  get(self,request):
        return self.getOpenSoDetailsData(request)

    def getOpenSoDetailsData(self, request, method = 'GET'):
        try:
            if method == 'PUT':
                data = request.data
            else:
                data = None 
            headers = data.get('headers',{}) if data else None
            export = request.GET.get('export')
            export_param = bool(int(export)) if export is not None else False
            isChildren_param = request.GET.get('isChildren')
            isChildren = bool(int(isChildren_param)) if isChildren_param else False

            report_name = request.GET.get('report_name')
            all_orders_flag = (request.GET.get('AOD') == 'true')
            allColors = ['Black', 'Red', 'Yellow', 'Green', 'White', 'Blue','']  # All colors for MTO orders
            all_kit_status = ['PK', 'NK', 'FK']  # All kit status
            colors = None
            page = int(request.GET.get('page', 1))
            page_size = int(request.GET.get('page_size', 15))
            kit_status = None
            if (not all_orders_flag): 
                colors=request.GET.get('Color').split(',')
                kit_status = request.GET.get('KitStatus')
                s = int(request.GET.get('S'))
                e = int(request.GET.get('E'))
            filter_data = request.data

            orders = None
            if all_orders_flag:
                colors = allColors  
                kit_status = all_kit_status
                all_orders_flag = (request.GET.get('AOD') == 'true')
                s = 0
                e = 30
                today = timezone.now().date()
                start_date = today + timedelta(days=s)
                end_date = today + timedelta(days=e)

                # Create a filter for white/blue (date-filtered) and others (no date filter)
                white_blue_filter = Q(color__in=['White', 'Blue']) & Q(due_date__range=(start_date, end_date))
                other_colors_filter = Q(color__in=colors) & ~Q(color__in=['White', 'Blue'])

                final_filter = white_blue_filter | other_colors_filter

                orders = OrderData.objects.filter(final_filter).values(
                    'order_id', 'item', 'line_id', 'color', 'actual_released_date', 'due_date', 'order_key',
                    'item__attributes', 'item__item_code', 'item__item_description', 'item__item_type__item_type',
                    'item__item_type__item_type_id', 'total_qty', 'pending_qty', 'pending_ccr_qty',
                    'plant__plant_id', 'plant__plant_name', 'dept__dept_id', 'dept__dept_name',
                    'customer__cust_code', 'customer__attribute', 'customer__cust_name',
                    'market_based_order_type', 'route__route_code', 'route__route_id', 'route__route_name',
                    'expected_due_date', 'order_value', 'ccr__ccr_id', 'ccr__ccr_code', 'ccr__ccr_name',
                    'ccr__capacity_per_day', 'computed_dd', 'order_attributes', 'line_order_attributes',
                    'vf_order_type','bpp'
                ).order_by('-bpp')
            # Check if 'White' or 'Blue' are in the colors list
            elif 'White' in colors or 'Blue' in colors:
                # Calculate date range based on today's date
                today = timezone.now().date()
                start_date = today + timedelta(days=s)
                end_date = today + timedelta(days=e)
                
                orders = OrderData.objects.filter(color__in=colors, due_date__range=[start_date, end_date]).values(
                    'order_id', 'item', 'line_id', 'color', 'actual_released_date', 'due_date','order_key', 'item__attributes', 'item__item_code',
                    'item__item_description', 'item__item_type__item_type', 'item__item_type__item_type_id', 'total_qty',
                    'pending_qty', 'pending_ccr_qty', 'plant__plant_id', 'plant__plant_name',
                    'dept__dept_id', 'dept__dept_name', 'customer__cust_code',
                    'customer__attribute', 'customer__cust_name', 'market_based_order_type',
                    'route__route_code', 'route__route_id', 'route__route_name', 'expected_due_date',
                    'order_value', 'ccr__ccr_id', 'ccr__ccr_code', 'ccr__ccr_name', 'ccr__capacity_per_day',
                    'computed_dd', 'order_attributes', 'line_order_attributes', 'vf_order_type','bpp'
                ).order_by('-bpp')
            else:
                # Query MTOOrderData for other colors without date range
                orders = OrderData.objects.filter(color__in=colors).values(
                    'order_id', 'item', 'line_id', 'color', 'actual_released_date', 'due_date','order_key', 'item__attributes', 'item__item_code',
                    'item__item_description', 'item__item_type__item_type', 'item__item_type__item_type_id', 'total_qty',
                    'pending_qty', 'pending_ccr_qty', 'plant__plant_id', 'plant__plant_name',
                    'dept__dept_id', 'dept__dept_name', 'customer__cust_code',
                    'customer__attribute', 'customer__cust_name', 'market_based_order_type',
                    'route__route_code', 'route__route_id', 'route__route_name', 'expected_due_date',
                    'order_value', 'ccr__ccr_id', 'ccr__ccr_code', 'ccr__ccr_name', 'ccr__capacity_per_day',
                    'computed_dd', 'order_attributes', 'line_order_attributes', 'vf_order_type','bpp'
                ).order_by('-bpp')

            orders = filter_order_data_by_params(orders, filter_data)
            order_attr_map = {
                data['order_key']: {
                    **(data.get('order_attributes') or {}),
                    **(data.get('line_order_attributes') or {}),
                    **(data.get('item_attributes') or {}),
                    **(data.get('computed_line_attributes') or {})
                }
                for data in orders if data.get('order_key')
            }
            query = Q()
            for order in orders:
                query |= Q(order_id=order['order_id'], line_item=order['line_id'])
            
            # this from queryset to polars df will conver the ORM to a dataframe and also a empty dataframe with columns if the data is not present
            orders_df = from_queryset_to_polars_df(orders,['order_id', 'item', 'line_id', 'color', 'actual_released_date', 'due_date','order_key', 'item__attributes', 'item__item_code',
                    'item__item_description', 'item__item_type__item_type', 'item__item_type__item_type_id', 'total_qty',
                    'pending_qty', 'pending_ccr_qty', 'plant__plant_id', 'plant__plant_name',
                    'dept__dept_id', 'dept__dept_name', 'customer__cust_code',
                    'customer__attribute', 'customer__cust_name', 'market_based_order_type',
                    'route__route_code', 'route__route_id', 'route__route_name', 'expected_due_date',
                    'order_value', 'ccr__ccr_id', 'ccr__ccr_code', 'ccr__ccr_name', 'ccr__capacity_per_day',
                    'computed_dd', 'order_attributes', 'line_order_attributes', 'vf_order_type','bpp'])
            item_codes = orders_df.select('item').to_series().to_list()
            logger.info("Fetched no of orders")
            if orders_df.is_empty():
                logger.info("No data available")
                return api_response(msg='No data available', data=[], status_code=status.HTTP_200_OK)

            item_batch_size_map = get_item_batchsize(item_codes)

            # Step 1 and 2: Fetch projection order IDs associated with the given order ID and line ID directly
            projection_order_plant_codes = ProjectionOrderDetails.objects.filter(
                query
            ).values_list(
                'order_plant_code', flat=True
            ).distinct()
            logger.info("Fetched projection orders plant")
            
            projection_orders = ProjectionOrder.objects.filter(order_plant_code__in=projection_order_plant_codes).select_related('projection_order_code').values(
                'order_id', 'cust_code', 'cust_name', 'order_date', 'plant_code',
                'projection_order_code__line_item', 'projection_order_code__item_code', 'projection_order_code__balance_order_qty' , 'projection_order_code__quantity' , 'projection_order_code__dispatch_quantity'
            )
            
            #fetched the dataframe for the projection orders
            projection_order_df =  from_queryset_to_polars_df(projection_orders,  [
                'order_id', 'cust_code', 'cust_name', 'order_date', 'plant_code',
                'projection_order_code__line_item', 'projection_order_code__item_code', 'projection_order_code__balance_order_qty' , 'projection_order_code__quantity' , 'projection_order_code__dispatch_quantity'
            ])
            logger.info("Fetched projection orders")

            # renamed column to identify such that i can determine the projection order are there for order df 
            projection_order_df = projection_order_df.rename( {'order_id' : 'order_id_po'})

            projection_order_df = projection_order_df.with_columns([
                pl.col('order_id_po').alias('order_id_po_raw'),
                pl.col('projection_order_code__line_item').alias('projection_order_code__line_item_raw')
            ])
            orders_df = orders_df.join(projection_order_df, left_on=['order_id', 'line_id'], right_on=['order_id_po', 'projection_order_code__line_item_raw'], how='left')
            orders_df = orders_df.filter(pl.col('order_id_po_raw').is_not_null())
            
            # calculating the actual order quantity for the orders
            orders_df = orders_df.with_columns(
            pl.when(
                (pl.col('projection_order_code__quantity').fill_null(0) -
                pl.col('projection_order_code__dispatch_quantity').fill_null(0)) < 0
            )
            .then(0)
            .otherwise(
                pl.col('projection_order_code__quantity').fill_null(0) -
                pl.col('projection_order_code__dispatch_quantity').fill_null(0)
            )
            .alias('actual_order_quantity')
            )

            
            # Call the common function to fetch leaf nodes
            leaf_item_codes = fetch_leaf_nodes()

            # Fetch data from BatchwiseComponentAllocation
            batchwise_component_allocations = BatchwiseComponentAllocation.objects.filter(
                query , item_code__in = leaf_item_codes
            ).values('order_id', 'line_item', 'item_code', 'order_qty','simulated_qty','stock_on_hand','stock_in_qc','stock_in_transit','parent_code','order_remaining','purchase_gap','item_srl_no')
            logger.info("Fetched Batchwise Component Allocations data")
            
            # fetched the batchwise data in the dataframe
            allocation_dict_df = from_queryset_to_polars_df(batchwise_component_allocations,[
                'order_id', 'line_item', 'item_code', 'order_qty','simulated_qty','stock_on_hand','stock_in_qc','stock_in_transit','parent_code'
                ,'order_remaining','purchase_gap','item_srl_no'
            ])

            allocation_dict_df = allocation_dict_df.with_row_count(name="row_nr")
            allocation_dict_df = allocation_dict_df.with_columns(
            (pl.col('stock_on_hand') + pl.col('stock_in_qc') + pl.col('stock_in_transit')).alias('rmall')
            )

            # getting the rm which are minimum for the order
            min_rmall_idx = allocation_dict_df.group_by(['order_id', 'line_item']).agg(
                pl.col('rmall').min().alias('min_rmall')
            )

            # Use those indices to get the desired rows 
            min_rm_allocation_dict_df = allocation_dict_df.join(min_rmall_idx, left_on=['order_id','line_item','rmall'], right_on=['order_id','line_item','min_rmall'])
            min_rm_allocation_dict_df = (
                min_rm_allocation_dict_df
                .sort("row_nr")  # ensures consistent ordering
                .unique(subset=["order_id", "line_item"], keep="first")
            )
            
            # maintaining this for calculating the number of full kit for the orders
            minRMData = min_rm_allocation_dict_df.rename({
                'item_code' : 'rm', 
                'order_qty' : 'rmqty',
                'rmall' : 'rmall',
                'simulated_qty' : 'eas',
                'purchase_gap' : 'pg',
                'item_srl_no':'item_srl_no'
            })
            
            # understanding the full kit status based on the total rmqty and order remaining for the orders
            allocation_data = allocation_dict_df.group_by(['order_id', 'line_item']).agg([
            pl.col('order_qty').sum().alias('order_qty_sum'),
            pl.col('order_remaining').sum().alias('order_remaining_sum')
            ])
            

            projection_order_item_codes = projection_order_df['projection_order_code__item_code'].to_list()
            all_item_codes = list(leaf_item_codes) + list(projection_order_item_codes)

            item_descriptions_df = from_queryset_to_polars_df(ItemMaster.objects.filter(item_code__in=all_item_codes).values('item_code', 'item_description'), [
                'item_code', 'item_description'
            ])
            logger.info("Fetched Item descriptions from ItemMaster")
            
            # getting the description for each rm 
            allocation_dict_df = allocation_dict_df.join(item_descriptions_df, left_on='item_code', right_on='item_code', how='left')            

            # Fetch all necessary BOMDetail objects in a single query
            bom_details = BOMDetail.objects.filter(component_item_code__in=leaf_item_codes).annotate(srl_no = Concat(
                Cast('bom_srl_no', CharField()),
                Value('_'),
                Cast('item_srl_no', CharField())
            )).values(
                'component_item_code', 'bom_srl_no__parent_item_code', 'component_qty','srl_no'
            )
            logger.info("Fetched BOMDetail data")

            bom_detail_dict = from_queryset_to_polars_df(bom_details,['component_item_code', 'bom_srl_no__parent_item_code', 'component_qty','srl_no'])
            

            # getting the component qty such that full kit can be calculated
            minRMData = minRMData.join(bom_detail_dict, left_on=['rm', 'parent_code', 'item_srl_no'],
                                   right_on=['component_item_code', 'bom_srl_no__parent_item_code', 'srl_no'], how='left')
            
            kit_allocation_data = None
            kit_allocation_data = {}

            batchwise_allocation_flag = is_batchwise_allocation()


            order_allocation_data = allocation_data.rename( {'order_id' : 'order_id_batchwise','line_item' : 'line_item_batchwise'})

            # renaming the column name such that the column can be mantained
            order_allocation_data = order_allocation_data.with_columns([
                pl.col('order_id_batchwise').alias('order_id_batchwise_raw'),
                pl.col('line_item_batchwise').alias('line_item_batchwise_raw')
            ])

            #filtering the orders such that if it is not available in batchwise full kit should not be calculated , joining with the allocation data for the orders 
            orders_df = orders_df.join(order_allocation_data , how = 'left' , left_on = ['order_id','line_id'] , right_on=['order_id_batchwise','line_item_batchwise']  )
            orders_df = orders_df.filter(pl.col('order_id_batchwise_raw').is_not_null() & pl.col('line_item_batchwise_raw').is_not_null())
            if batchwise_allocation_flag:
                # merging for calculating the full kit based on the component qty
                orders_df = orders_df.join(minRMData, left_on = ['order_id','line_id'], right_on = ['order_id','line_item'] , how = 'left' )

                # conditional statement for the fka calculation
                orders_df = orders_df.with_columns(
                pl.when((pl.col('component_qty').is_not_null()) & (pl.col('component_qty') != 0))
                .then((pl.col('rmall') / pl.col('component_qty')).round(0))
                .otherwise(0)
                .alias('fka')
            )
                # determining FK based on the order qty and order remaining sum for the children of the orders
                orders_df = orders_df.with_columns(
                pl.when(pl.col('order_qty_sum') == pl.col('order_remaining_sum')).then(pl.lit('NK'))
                .when(pl.col('order_remaining_sum') == 0).then(pl.lit('FK'))
                .when(
                    (pl.col('order_qty_sum') > pl.col('order_remaining_sum')) &
                    (pl.col('order_remaining_sum') > 0)
                ).then(pl.lit('PK'))
                .otherwise(pl.lit('')).alias('kit_value')
                )
                orders_df = orders_df.drop(['rm','rmqty','pg'])
            else:
                # for partial allocation 
                kit_allocation_data = KitAllocation.objects.filter(query).values('order_id', 'line_item', 'plant_code', 'bom_level', 'no_of_kits')
                kit_allocation_data_df = from_queryset_to_polars_df(kit_allocation_data,[
                    'order_id', 'line_item', 'plant_code', 'bom_level', 'no_of_kits'
                ])

                # attaching the bom level as for the no of kits from the kit allocation
                orders_df = orders_df.with_columns(pl.lit(0).alias("bom_level"))

                # getting the no of kits by merging the kit allocation data in the order df and that no of kits will be the full kit available
                orders_df = orders_df.join(kit_allocation_data_df, left_on=['order_id','line_id','plant_code','bom_level'], right_on=['order_id','line_item','plant_code','bom_level'], how = 'left' )
                orders_df = orders_df.with_columns(pl.col('no_of_kits').fill_null(0))
                orders_df = orders_df.with_columns(pl.col('no_of_kits').alias('fka'))
                orders_df = orders_df.with_columns(
                    pl.when(pl.col('no_of_kits') == 0).then(pl.lit('NK'))
                    .when(pl.col('actual_order_quantity') == pl.col('no_of_kits')).then(pl.lit('FK'))
                    .when((pl.col('actual_order_quantity') > pl.col('no_of_kits')) & (pl.col('no_of_kits') > 0)).then(pl.lit('PK'))
                    .otherwise(pl.lit('')).alias('kit_value')
                )
            logger.info("Fetched kit allocation details")
            

            orders_df = orders_df.with_columns([
            pl.when(pl.col('kit_value') == 'FK').then(pl.lit('Full Kit'))
            .when(pl.col('kit_value') == 'PK').then(pl.lit('Partial Kit'))
            .when(pl.col('kit_value') == 'NK').then(pl.lit('No Kit'))
            .otherwise(pl.lit('')).alias('fk_status'),

            pl.when(pl.col('kit_value') == 'FK').then(pl.lit('Purple'))
            .when((pl.col('kit_value') == 'NK') | (pl.col('kit_value') == 'PK')).then(pl.lit('Orange'))
            .otherwise(pl.lit('')).alias('rm_color')
            ])
            # orders_df = orders_df.fill_nan(None).fill_null(None)
            if not all_orders_flag:
                orders_df = orders_df.filter(pl.col('kit_value') == kit_status)
            if not export_param:
                record_count , nop = get_order_information(orders_df, page , page_size)
                orders_df = get_pagewise_data(orders_df , page , page_size)
            
            eco_stock_data = EcoStock.objects.filter(
                item_code__in=leaf_item_codes,
                type__in=['StockInHand', 'StockInQC', 'StockInTransit']
            ).values('item_code','plant_code').annotate(eco_total_qty=Sum('quantity'))
            logger.info("Fetched EcoStock data")

            eco_stock_dict = from_queryset_to_polars_df(eco_stock_data,['item_code','plant_code','eco_total_qty'])
            allocation_dict_df = allocation_dict_df.join(orders_df , left_on = ['order_id','line_item'], right_on=['order_id','line_id'] , how='left')
            allocation_dict_df = allocation_dict_df.join(eco_stock_dict, left_on = ['item_code','plant__plant_id'],right_on=['item_code','plant_code'],how = 'left')
            allocation_dict_df = allocation_dict_df.with_columns(pl.col('eco_total_qty').fill_null(0).alias('rma'))
            allocation_dict_df = allocation_dict_df.rename({
                "rm_color" : "clr",
                "item_description" : "rmd",
                'item_code' : 'rm', 
                'order_qty' : 'rmqty',
                'rmall' : 'rmall',
                'purchase_gap' : 'pg',
            })
            allocations_by_order = allocation_dict_df.group_by(['order_id', 'line_item']).agg([
            pl.struct(['rm', 'rmd', 'clr', 'rmqty', 'pg', 'rmall']).alias('children')
            ])

            orders_df = orders_df.join(allocations_by_order, left_on=['order_id', 'line_id'], right_on=['order_id', 'line_item'], how='left')
            
            orders_df = orders_df.join(item_descriptions_df , left_on = ['projection_order_code__item_code'] , right_on = ['item_code'], how = 'left')

            columns_map = {
                "color" : "cp",
                "projection_order_code__line_item" : "oli",
                "order_id" : "on",
                "item" : "ic",
                "actual_order_quantity" : "oq",
                "fka" : "fka",
                "cust_name" : "cn",
                "cust_code" : "cc",
                "order_date" : "ord",
                "due_date" : "odd",
                "children" : "children",
                "plant__plant_id" : "pl",
                "plant_code" : "pln",
                "order_key" : "order_key",
                "fk_status" : "fk_status",
                "item__item_description" : "fgd",
                "item__item_code" : "fgc",
                "actual_released_date" : "ordRD"

            }

            orders_df = orders_df.rename( columns_map)
            column_list = list(columns_map.values())
            orders_df = orders_df[column_list]

            filtered_data = orders_df.to_dicts()
            for data in filtered_data:
                data.update(order_attr_map.get(data['order_key'], {}))
                data['bs'] = item_batch_size_map.get(data.get('ic',""))
            
            if export is not None:
                if filtered_data is None or len(filtered_data) == 0:
                    logger.info("No data available")
                    return api_response(msg='No data available', data=[], status_code=status.HTTP_200_OK)

                return CustomExcelExport(
                    filtered_data,
                    report_name,
                    headers,
                    isGrouped=True,
                    isChildren=isChildren,
                    child_element=eChildName.children.value,
                    name_of_report_parent=eReportName.material_so.value,
                    name_of_report_child=eReportName.material_so_child.value
                    )
            paginator = MTOPagination()
            paginated_response_data = paginator.create_paginated_response(request, filtered_data, nop , record_count)

            logger.info("Returning the paginated response")
            return api_response(data = paginated_response_data, msg="Data fetched successfully", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred: {str(e)}")
            return api_response(error=f"Object does not exist: {str(e)}", status_code=status.HTTP_400_BAD_REQUEST)


    # def getOpenSoDetailsData_old(self, request, method = 'GET'):
    #     try:
    #         if method == 'PUT':
    #             data = request.data
    #         else:
    #             data = None 
    #         headers = data.get('headers',{}) if data else None
    #         export = request.GET.get('export')
    #         report_name = request.GET.get('report_name')
    #         all_orders_flag = (request.GET.get('AOD') == 'true')
    #         allColors = ['Black', 'Red', 'Yellow', 'Green', 'White', 'Blue','']  # All colors for MTO orders
    #         all_kit_status = ['PK', 'NK', 'FK']  # All kit status
    #         colors = None
    #         kit_status = None
    #         if (not all_orders_flag): 
    #             colors=request.GET.get('Color').split(',')
    #             kit_status = request.GET.get('KitStatus')
    #             s = int(request.GET.get('S'))
    #             e = int(request.GET.get('E'))
    #         filter_data = request.data

    #         orders = None
    #         if all_orders_flag:
    #             colors = allColors  
    #             kit_status = all_kit_status
    #             all_orders_flag = (request.GET.get('AOD') == 'true')
    #             s = 0
    #             e = 30
    #             today = timezone.now().date()
    #             start_date = today + timedelta(days=s)
    #             end_date = today + timedelta(days=e)

    #             # Create a filter for white/blue (date-filtered) and others (no date filter)
    #             white_blue_filter = Q(color__in=['White', 'Blue']) & Q(due_date__range=(start_date, end_date))
    #             other_colors_filter = Q(color__in=colors) & ~Q(color__in=['White', 'Blue'])

    #             final_filter = white_blue_filter | other_colors_filter

    #             orders = OrderData.objects.filter(final_filter).values(
    #                 'order_id', 'item', 'line_id', 'color', 'actual_released_date', 'due_date', 'order_key',
    #                 'item__attributes', 'item__item_code', 'item__item_description', 'item__item_type__item_type',
    #                 'item__item_type__item_type_id', 'total_qty', 'pending_qty', 'pending_ccr_qty',
    #                 'plant__plant_id', 'plant__plant_name', 'dept__dept_id', 'dept__dept_name',
    #                 'customer__cust_code', 'customer__attribute', 'customer__cust_name',
    #                 'market_based_order_type', 'route__route_code', 'route__route_id', 'route__route_name',
    #                 'expected_due_date', 'order_value', 'ccr__ccr_id', 'ccr__ccr_code', 'ccr__ccr_name',
    #                 'ccr__capacity_per_day', 'computed_dd', 'order_attributes', 'line_order_attributes',
    #                 'vf_order_type','bpp'
    #             ).order_by('-bpp')
    #         # Check if 'White' or 'Blue' are in the colors list
    #         elif 'White' in colors or 'Blue' in colors:
    #             # Calculate date range based on today's date
    #             today = timezone.now().date()
    #             start_date = today + timedelta(days=s)
    #             end_date = today + timedelta(days=e)
                
    #             orders = OrderData.objects.filter(color__in=colors, due_date__range=[start_date, end_date]).values(
    #                 'order_id', 'item', 'line_id', 'color', 'actual_released_date', 'due_date','order_key', 'item__attributes', 'item__item_code',
    #                 'item__item_description', 'item__item_type__item_type', 'item__item_type__item_type_id', 'total_qty',
    #                 'pending_qty', 'pending_ccr_qty', 'plant__plant_id', 'plant__plant_name',
    #                 'dept__dept_id', 'dept__dept_name', 'customer__cust_code',
    #                 'customer__attribute', 'customer__cust_name', 'market_based_order_type',
    #                 'route__route_code', 'route__route_id', 'route__route_name', 'expected_due_date',
    #                 'order_value', 'ccr__ccr_id', 'ccr__ccr_code', 'ccr__ccr_name', 'ccr__capacity_per_day',
    #                 'computed_dd', 'order_attributes', 'line_order_attributes', 'vf_order_type','bpp'
    #             ).order_by('-bpp')
    #         else:
    #             # Query MTOOrderData for other colors without date range
    #             orders = OrderData.objects.filter(color__in=colors).values(
    #                 'order_id', 'item', 'line_id', 'color', 'actual_released_date', 'due_date','order_key', 'item__attributes', 'item__item_code',
    #                 'item__item_description', 'item__item_type__item_type', 'item__item_type__item_type_id', 'total_qty',
    #                 'pending_qty', 'pending_ccr_qty', 'plant__plant_id', 'plant__plant_name',
    #                 'dept__dept_id', 'dept__dept_name', 'customer__cust_code',
    #                 'customer__attribute', 'customer__cust_name', 'market_based_order_type',
    #                 'route__route_code', 'route__route_id', 'route__route_name', 'expected_due_date',
    #                 'order_value', 'ccr__ccr_id', 'ccr__ccr_code', 'ccr__ccr_name', 'ccr__capacity_per_day',
    #                 'computed_dd', 'order_attributes', 'line_order_attributes', 'vf_order_type','bpp'
    #             ).order_by('-bpp')
    #         orders = filter_order_data_by_params(orders, filter_data)
    #         order_ids = [order['order_id'] for order in orders]
    #         item_codes = [data['item'] for data in orders]
    #         distinct_order_ids = set(order_ids)
    #         item_codes = [data['line_id'] for data in orders]
    #         distinct_line_ids = set(item_codes)
    #         logger.info("Fetched no of orders")
    #         query = Q()
    #         for order in orders:
    #             query |= Q(order_id=order['order_id'], line_item=order['line_id'])

    #         item_batch_size_map = get_item_batchsize(item_codes)

    #         # Step 1 and 2: Fetch projection order IDs associated with the given order ID and line ID directly
    #         projection_order_plant_codes = ProjectionOrderDetails.objects.filter(
    #             query
    #         ).values_list(
    #             'order_plant_code', flat=True
    #         )

    #         # Directly fetch the order_ids from ProjectionOrder using distinct order_plant_codes in a single query
    #         projection_order_ids = ProjectionOrder.objects.filter(
    #             order_plant_code__in=projection_order_plant_codes
    #         ).values_list('order_id', flat=True).distinct()
            
    #         projection_orders = ProjectionOrder.objects.filter(order_id__in=projection_order_ids).prefetch_related('projection_order_code').values(
    #             'order_id', 'cust_code', 'cust_name', 'order_date', 'plant_code',
    #             'projection_order_code__line_item', 'projection_order_code__item_code', 'projection_order_code__balance_order_qty' , 'projection_order_code__quantity' , 'projection_order_code__dispatch_quantity'
    #         )

    #         projection_order_dict = {(po['order_id'], po['projection_order_code__line_item']): po for po in projection_orders}
    #         logger.info("Fetched projection orders")

    #         # Call the common function to fetch leaf nodes
    #         leaf_item_codes = fetch_leaf_nodes()

    #         # Fetch data from BatchwiseComponentAllocation
    #         batchwise_component_allocations = BatchwiseComponentAllocation.objects.filter(
    #             query , item_code__in = leaf_item_codes
    #         ).values('order_id', 'line_item', 'item_code', 'order_qty','simulated_qty','stock_on_hand','stock_in_qc','stock_in_transit','parent_code','order_remaining','purchase_gap')
    #         logger.info("Fetched Batchwise Component Allocations data")
            
    #         # Organize BatchwiseComponentAllocation data by order_id and line_item
    #         allocation_dict = {}
    #         for allocation in batchwise_component_allocations:
    #             allocation_key = (allocation['order_id'], allocation['line_item'])
    #             # if allocation['item_code'] in leaf_item_codes:
    #             if allocation_key not in allocation_dict:
    #                 allocation_dict[allocation_key] = []
    #             allocation_dict[allocation_key].append({
    #                 "rm": allocation['item_code'],
    #                 "rmqty": allocation['order_qty'],
    #                 "rmall": allocation['stock_on_hand'] + allocation['stock_in_qc'] + allocation['stock_in_transit'],
    #                 "eas": allocation['simulated_qty'] or 0,
    #                 "order_remaining": allocation['order_remaining'],
    #                 "order_qty": allocation['order_qty'],
    #                 "pg" : allocation['purchase_gap'],
    #             })

    #         # Fetch item descriptions from ItemMaster
    #         all_item_codes = set([po['projection_order_code__item_code'] for po in projection_orders])
    #         all_item_codes.update(leaf_item_codes)
    #         item_descriptions = {item['item_code']: item['item_description'] for item in ItemMaster.objects.filter(item_code__in=all_item_codes).values('item_code', 'item_description')}
    #         logger.info("Fetched Item descriptions from ItemMaster")

    #         # Fetch data from EcoStock
    #         eco_stock_data = EcoStock.objects.filter(
    #             item_code__in=leaf_item_codes,
    #             type__in=['StockInHand', 'StockInQC', 'StockInTransit']
    #         ).values('item_code','plant_code').annotate(total_qty=Sum('quantity'))
    #         logger.info("Fetched EcoStock data")

    #         eco_stock_dict = {(es['item_code'],es['plant_code']): es['total_qty'] for es in eco_stock_data}

    #         # Fetch all necessary BOMDetail objects in a single query
    #         bom_details = BOMDetail.objects.filter(component_item_code__in=leaf_item_codes).values(
    #             'component_item_code', 'bom_srl_no__parent_item_code', 'component_qty'
    #         )
    #         logger.info("Fetched BOMDetail data")

    #         bom_detail_dict = {}
    #         for detail in bom_details:
    #             key = (detail['component_item_code'], detail['bom_srl_no__parent_item_code'])
    #             bom_detail_dict[key] = detail['component_qty']

    #         kit_allocation_data = None
    #         kit_allocation_data = {}
    #         if not is_batchwise_allocation():
    #             kit_allocation_data = get_kit_allocation_data(query)
    #         logger.info("Fetched kit allocation details")

    #         data = []
    #         for order in orders:
    #             order_id = order["order_id"]
    #             line_id = order["line_id"]
    #             projection_order = projection_order_dict.get((order_id, line_id), {})
    #             if projection_order:
    #                 actual_order_quantity = max((projection_order.get("projection_order_code__quantity") or 0) - (projection_order.get("projection_order_code__dispatch_quantity") or 0),0)
    #             else:
    #                 actual_order_quantity = 0 
    #             if is_batchwise_allocation():
    #                 line_item = allocation_dict.get((order_id, projection_order.get("projection_order_code__line_item")), [])

    #                 if not projection_order or not line_item:
    #                     continue  # Skip if projection_order is empty or line_item is empt

    #                 # Calculate cumulative order quantities and remaining quantities
    #                 cum_ord_qty = sum(child['order_qty'] for child in line_item)
    #                 cum_rem_qty = sum(child['order_remaining'] for child in line_item)

    #                 # Determine the value for "kit"
    #                 order_kit_status = None
    #                 if cum_ord_qty == cum_rem_qty:
    #                     order_kit_status = "NK"
    #                 elif cum_rem_qty == 0:
    #                     order_kit_status = "FK"
    #                 elif (cum_rem_qty > 0) and (cum_rem_qty < cum_ord_qty):
    #                     order_kit_status = "PK"
    #             else:
    #                 if not projection_order:
    #                     continue  # Skip if projection_order is empty or line_item is empt
    #                 order_fullkit_value = None
    #                 if kit_allocation_data:
    #                     order_fullkit_value = get_order_fullkit_value(kit_allocation_data,order_id,line_id,projection_order.get("plant_code"))
    #                     if order_fullkit_value == actual_order_quantity:
    #                         order_kit_status = "FK"
    #                     elif order_fullkit_value < actual_order_quantity and order_fullkit_value != 0:
    #                         order_kit_status = "PK"
    #                     elif order_fullkit_value == 0:
    #                         order_kit_status = "NK"


    #             # childrens = allocation_dict.get((order_id, projection_order.get("projection_order_code__line_item")), [])
    #             # if order_kit_status == "PK":
    #             #     if childrens:
    #             #         for data_rm in childrens:
    #             #             if data_rm.get('order_remaining') == 0 and data_rm.get('order_qty')!=0:
    #             #                 order_kit_status = "NK"
                                
    #             combined_data = {
    #                 "cp": order["color"],
    #                 "oli": projection_order.get("projection_order_code__line_item"),
    #                 "on": order_id,
    #                 "ic" : order['item'],
    #                 "fgc": projection_order.get("projection_order_code__item_code"),
    #                 "fgd": item_descriptions.get(projection_order.get("projection_order_code__item_code"), ""),
    #                 "oq": actual_order_quantity,
    #                 "bs": 0,
    #                 "fka": 0,
    #                 "cn": projection_order.get("cust_name"),
    #                 "cc": projection_order.get("cust_code"),
    #                 "ord": projection_order.get("order_date"),
    #                 "odd": order['due_date'],
    #                 "ordRD": order["actual_released_date"],
    #                 "kit_value":order_kit_status,
    #                 "children": allocation_dict.get((order_id, projection_order.get("projection_order_code__line_item")), []),
    #                 "pl": order.get("plant__plant_id"),
    #                 "pln": projection_order.get("plant_code"),
    #             }
    #             line_attributes = order['line_order_attributes']
    #             if line_attributes:
    #                 combined_data.update(line_attributes)
    #             order_attributes = order['order_attributes']
    #             if order_attributes:
    #                 combined_data.update(order_attributes)
    #             data.append(combined_data)
            
    #          # Filter data based on the provided KitStatus
    #         if all_orders_flag:
    #             filtered_data = [item for item in data if item["kit_value"] in kit_status]
    #         else:
    #             filtered_data = [item for item in data if item["kit_value"] == kit_status]
    #         # Now perform the batch size calculations
    #         logger.info("Performing batch size calculations")

    #         for combined_data in filtered_data:
    #             order_id = combined_data["on"]
    #             line_id = combined_data["oli"]
    #             fk_order_qty = combined_data["oq"]
    #             order_status = combined_data["kit_value"]
    #             projection_order = projection_order_dict.get((order_id, line_id), {})
    #             plant_code = combined_data["pln"]

    #             # Calculate batch size
    #             children_data = allocation_dict.get((order_id, projection_order.get("projection_order_code__line_item")), [])
    #             adjusted_rmall_values = [(child['rmall'], child['rm'], child['rmall'] + child['eas']) for child in children_data]
    #             min_rmall, min_rm, bs_value = min(adjusted_rmall_values, key=lambda x: x[0]) if is_batchwise_allocation() else (0, None, 0)

    #             # Find parent_code based on min_rm_item_code
    #             parent_code = next((allocation['parent_code'] for allocation in batchwise_component_allocations if allocation['item_code'] == min_rm and allocation['order_id'] == order_id), None)

    #             # Fetch component_qty from bom_detail_dict and calculate fka_value
    #             component_qty = bom_detail_dict.get((min_rm, parent_code))

    #             fka_value = 0

    #             if is_batchwise_allocation():
    #                 if order_status == "FK":
    #                     fka_value = fk_order_qty
    #                 else:
    #                     fka_value = round(min_rmall / component_qty, 2) if component_qty else 0
    #             else:
    #                 if kit_allocation_data:
    #                     if order_status == "FK":
    #                         fka_value = fk_order_qty
    #                     elif kit_allocation_data:
    #                         fka_value = get_order_fullkit_value(kit_allocation_data,order_id,line_id,plant_code)
                
    #             combined_data["bs"] = item_batch_size_map.get(combined_data['ic'],1)
    #             combined_data["fka"] = fka_value

    #             color = ""
    #             if order_status == "FK":
    #                 color="Purple"
    #             elif order_status == "PK" or order_status=="NK":
    #                 color="Orange"

    #             ord_status = ""
    #             if order_status == "PK":
    #                 ord_status = "Partial Kit"
    #             elif order_status == "NK":
    #                 ord_status = "No Kit"
    #             elif order_status == "FK":
    #                 ord_status = "Full Kit"
                
    #             combined_data["fk_status"] = ord_status

    #             for child in combined_data["children"]:
    #                 child["clr"]= color
    #                 child["rmd"] = item_descriptions.get(child["rm"], "")
    #                 child["rma"] = eco_stock_dict.get((child["rm"],combined_data['pl']), 0)

    #                 del child["order_remaining"]
    #                 del child["eas"]
    #         # if filter_data is not None :
    #         #     filtered_data = filter_attribute_data_by_params(filtered_data, filter_data) 
    #         #custom sorting order based on colors
    #         color_order = {"Black": 0,"Red": 1,"Yellow": 2,"Green": 3,"White": 4,"Blue": 5}
    #         filtered_data.sort(key=lambda x: color_order.get(x["cp"], float('inf')))
    #         for item in filtered_data:
    #             del item["kit_value"]
    #         if export is not None:
    #             return ExcelExportData(filtered_data,report_name,headers)
    #         paginator = CustomPagination()
    #         paginated_response_data = paginator.paginate_queryset(filtered_data, request)

    #         logger.info("Returning the paginated response")
    #         return paginator.get_paginated_response(paginated_response_data, msg="Data fetched successfully", status_code=status.HTTP_200_OK)
    #     except Exception as e:
    #         logger.error(f"Exception occurred: {str(e)}")
    #         return api_response(error=f"Object does not exist: {str(e)}", status_code=status.HTTP_400_BAD_REQUEST)


# Get material requirement data            
class GetMaterialRequirementDataView(APIView):
    pagination_class = CustomPagination

    @swagger_auto_schema(
        manual_parameters=[
            openapi.Parameter(
                'releaseDate',
                openapi.IN_QUERY,
                description="Pass the release date",
                type=openapi.TYPE_STRING,
                
            ),
            openapi.Parameter(
                'export', 
                openapi.IN_QUERY, 
                type=openapi.TYPE_INTEGER, 
                description='Excel export parameters'
            ), 
            openapi.Parameter(
                'report_name', 
                openapi.IN_QUERY, 
                type=openapi.TYPE_STRING, 
                description='report name parameter'
            ),
        ],
        responses={200: 'Success', 404: 'Not Found'}
    )

    def getColorPercentages(self , row):
        color_percentages = {}
        color_mapping = get_color_mapping()
        total_orders = row['nooi']
        color_percentages = {color_mapping.get(color, color):round((count / total_orders) * 100, 2) for color, count in row["colors"].items()}
        return color_percentages

    def get(self, request): 
        return self.materialRequirementData(request) 

    def put(self,request): 
        return self.materialRequirementData(request,method = 'PUT')
    
    def materialRequirementData(self, request, format=None, method = 'GET'):
        try:
            headers = None
            if method == 'PUT':
                filter_data = request.data
                headers = filter_data.get('headers',{}) if filter_data else None
            else:
                filter_data = None

            export = request.GET.get('export')
            export_param = bool(int(export)) if export else None
            report_name = request.GET.get('report_name')
            page = int(request.GET.get('page', 1))
            page_size = int(request.GET.get('page_size', 10))

            release_date = request.GET.get('releaseDate')
            logger.info(f"Received GET request with releaseDate: {release_date}")
            data = request.data
            if not release_date:
                logger.error("releaseDate parameter is required")
                return api_response(error="releaseDate parameter is required", status_code=status.HTTP_400_BAD_REQUEST)
            
            product_permissions,location_permissions,is_admin = GetUserDetails(data)
            logger.info('Permission data is fetched from the payload')  

            # from ccr_id field all are required for filter api
            orders = OrderData.objects.filter(planned_release_date__lte=release_date).values('order_id', 'line_id', 'color', 'planned_release_date',
                'ccr__ccr_id', 'customer__cust_code', 'customer__cust_name', 'plant__plant_name', 'item__item_description',
                'dept__dept_id', 'order_value', 'vf_order_type', 'item__item_code')
            orders = DataPermissionFilterForOrderData(orders,product_permissions,location_permissions,is_admin)
            logger.info('Filtered the order data based on the permissions of the user')

            order_color_map = {(order['order_id'], order['line_id']): order['color'] for order in orders}
            logger.info("Fetched no of orders")

            if filter_data:
                orders = filter_order_data_by_params(orders, filter_data)

            # Call the common function to fetch leaf nodes (RM present at leaf node)
            leaf_item_codes = fetch_leaf_nodes()
            
            orders_df = pd.DataFrame(list(orders))
            # Fetch ItemMaster descriptions
            item_master = ItemMaster.objects.filter(item_code__in=leaf_item_codes)

            # Creating the dataframe for item master to directly merge the description based on item code
            item_master_df = pd.DataFrame(list(item_master.values('item_code', 'item_description')), columns = ['item_code', 'item_description'])
            logger.info("Fetched ItemMaster descriptions")

            order_id_list = orders_df['order_id'].unique().tolist()
            line_id_list = orders_df['line_id'].unique().tolist()

            eco_stock = EcoStock.objects.filter(item_code__in=leaf_item_codes,).values('item_code').annotate(
                in_stk=Case(
                    When(type='StockInHand', then=Sum('quantity')),
                    default=Value(0),
                    output_field=IntegerField(),
                ),
                in_transit=Case(
                    When(type__in=['StockInQC', 'StockInTransit'], then=Sum('quantity')),
                    default=Value(0),
                    output_field=IntegerField(),
                )
            )
            eco_stock_df = pd.DataFrame(list(eco_stock))

            # aggregating based on the item code and adding the stock and transit
            eco_stock_df = eco_stock_df.groupby('item_code').agg(in_stk = ('in_stk','sum') , in_transit = ('in_transit','sum'))

            pending_po = PendingOrder.objects.filter(item_code__in = leaf_item_codes, type__in = 'Pending_PO' ).values('item_code', 'type', 'order_qty')
            
            # creating the dataframe for pending po if there else use the column name
            pending_po_df = pd.DataFrame(list(pending_po),columns=['item_code', 'type', 'order_qty'])
            logger.info("Fetched EcoStock and PendingOrder data")

            # if not pending_po_df.empty:
            #merging the qty based on the item code in the eco stock 
            eco_stock_df = eco_stock_df.merge(pending_po_df, on='item_code', how='left', suffixes=('', '_po'))
            if 'order_qty_po' not in eco_stock_df.columns:
                eco_stock_df['order_qty_po'] = 0
            eco_stock_df['ppo'] = eco_stock_df['order_qty_po'].fillna(0).astype(int)

            batchwise_component_allocations = BatchwiseComponentAllocation.objects.filter(
                order_id__in=order_id_list,
                line_item__in=line_id_list,
                item_code__in=leaf_item_codes
            ).values('order_id', 'line_item', 'item_code','order_remaining')
            logger.info("Fetched Batchwise Component Allocations data")

            #converting the batchwise component into df 
            batchwise_component_allocations_df = pd.DataFrame(list(batchwise_component_allocations),columns=['order_id', 'line_item', 'item_code', 'order_remaining'])
            
            # attaching the colors such that in one iteration i can get the color and count the orders
            batchwise_component_allocations_df = batchwise_component_allocations_df.merge(orders_df[['order_id', 'line_id', 'color']], left_on=['order_id', 'line_item'],  
            right_on=['order_id','line_id'],how='left')
            
            # grouping the batchwise data based on item code and counting the number of orders impacted and sum of order remaining
            allocation_summary_df = batchwise_component_allocations_df.groupby('item_code').agg(
                nooi=('order_id', 'count'),  # Count of unique order IDs
                rmr=('order_remaining', 'sum')  # Sum of order_remaining
            ).reset_index()
            
            color_mapping = get_color_mapping()
            
            # attaching the colors as default for all the order which will be having the item code in allocation summary
            allocation_summary_df['colors'] = allocation_summary_df['item_code'].apply(lambda x: defaultdict(int))
            allocation_summary_df['colors'] = allocation_summary_df['colors'].apply(lambda x: {color: 0 for color in color_mapping.values()})
            logger.info("Created allocation summary DataFrame")


            color_counts = {key : value for key , value in batchwise_component_allocations_df.groupby('item_code')}
            # counting the item code and the order with the specific color in this section of the code
            for item_code , row_group in color_counts.items():
                for index, row in row_group.iterrows():
                    if item_code in  allocation_summary_df['item_code'].values:
                        color = row['color']
                        if color in color_mapping:
                            mapped_color = color_mapping[color]
                            idx = allocation_summary_df.index[allocation_summary_df['item_code'] == item_code][0]
                            allocation_summary_df.at[idx, 'colors'][mapped_color] += 1

            logger.info("Defined color mapping dictionary")
            
            allocation_summary_df['cp'] = [[] for _ in range(len(allocation_summary_df))]  # Initialize 'cp' column with empty lists
            
            # attaching the color percentages or the number of order contributing towards the color priority of the item code 
            for index , row in allocation_summary_df.iterrows():
                color_percentages = self.getColorPercentages(row)
                allocation_summary_df.at[index, 'cp'] = [color_percentages]            
            logger.info("Created color percentages for each item code")

            data = allocation_summary_df.to_dict(orient='records')
            data.sort(key=sort_color_priority)
            allocation_summary_df  = pd.DataFrame(list(data))

            # applying the pagination on the generated data because the color priority based sorting is required 
            record_count  , nop = get_order_information(allocation_summary_df , page , page_size) 
            allocation_summary_df = get_pagewise_data(allocation_summary_df , page , page_size)

            # renaming the column to be send in the response 
            allocation_summary_df.rename(columns = {'item_code': 'rmc', 'nooi': 'nooi', 'rmr': 'rmr'}, inplace=True)
            allocation_summary_df['msrm'] = allocation_summary_df['rmr']
            allocation_summary_df['rd'] = release_date
            allocation_summary_df['net_r'] = 0
            allocation_summary_df['rmh'] = 0
            allocation_summary_df['rmt'] = 0
            allocation_summary_df['ppo'] = 0

            # attaching the item description to the item code in the allocation summary 
            allocation_summary_df = allocation_summary_df.merge(item_master_df , left_on='rmc', right_on='item_code', how='left', suffixes=('', '_eco'))
            allocation_summary_df['rmd'] = allocation_summary_df['item_description'].fillna('')
            
            data_df = pd.DataFrame(allocation_summary_df,columns=['cp', 'rmc', 'rmd', 'nooi', 'rmr', 'msrm', 'rd', 'net_r', 'rmh', 'rmt', 'ppo'])
            data_df = data_df.merge(eco_stock_df , left_on='rmc', right_on='item_code', how='left', suffixes=('', '_eco'))
            data_df['rmh'] = data_df['in_stk'].fillna(0).astype(int)
            data_df['rmt'] = data_df['in_transit'].fillna(0).astype(int)
            data_df['ppo'] = data_df['ppo'].fillna(0).astype(int)
            data_df['net_r'] = np.maximum(data_df['rmr'] - data_df['rmh'] - data_df['ppo'],0)
            data_df = data_df.astype(object).where(pd.notna(data_df), None)
            logger.info("merged additional attributes in data")

            data = data_df.to_dict(orient='records')

            if export_param:
                if report_name and headers:
                    return ExcelExportData(data, report_name, eReportName.materialRequirement.value, headers)
                else:
                    return api_response(msg=f'report name or header is not provided', status_code=status.HTTP_400_BAD_REQUEST)

            paginator = MTOPagination()
            paginated_response_data = paginator.create_paginated_response(request , data , nop , record_count)

            logger.info("Prepared response data successfully")
            return api_response(data = paginated_response_data, msg="Data fetched successfully", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred: {str(e)}")
            return api_response(error=f"Object does not exist: {str(e)}", status_code=status.HTTP_400_BAD_REQUEST)

    # def materialRequirementData_old(self, request, format=None, method = 'GET'):
    #     try:
    #         headers = None
    #         if method == 'PUT':
    #             filter_data = request.data
    #             headers = filter_data.get('headers',{}) if filter_data else None
    #         else:
    #             filter_data = None

    #         export = request.GET.get('export')
    #         export_param = bool(int(export)) if export else None
    #         report_name = request.GET.get('report_name')

    #         release_date = request.GET.get('releaseDate')
    #         logger.info(f"Received GET request with releaseDate: {release_date}")
    #         data = request.data
    #         if not release_date:
    #             logger.error("releaseDate parameter is required")
    #             return api_response(error="releaseDate parameter is required", status_code=status.HTTP_400_BAD_REQUEST)
            
    #         product_permissions,location_permissions,is_admin = GetUserDetails(data)
    #         logger.info('Permission data is fetched from the payload')  

    #         # from ccr_id field all are required for filter api
    #         orders = OrderData.objects.filter(planned_release_date__lte=release_date).values('order_id', 'line_id', 'color', 'planned_release_date',
    #             'ccr__ccr_id', 'customer__cust_code', 'customer__cust_name', 'plant__plant_name', 'item__item_description',
    #             'dept__dept_id', 'order_value', 'vf_order_type', 'item__item_code')
    #         orders = DataPermissionFilterForOrderData(orders,product_permissions,location_permissions,is_admin)
    #         logger.info('Filtered the order data based on the permissions of the user')

    #         order_color_map = {(order['order_id'], order['line_id']): order['color'] for order in orders}
    #         logger.info("Fetched no of orders")

    #         if filter_data:
    #             orders = filter_order_data_by_params(orders, filter_data)

    #         # Call the common function to fetch leaf nodes (RM present at leaf node)
    #         leaf_item_codes = fetch_leaf_nodes()

    #         # Fetch ItemMaster descriptions
    #         item_master_map = {item.item_code: item.item_description for item in ItemMaster.objects.filter(item_code__in=leaf_item_codes)}
    #         logger.info("Fetched ItemMaster descriptions")

    #         order_id_list = [order['order_id'] for order in orders]
    #         line_id_list = [order['line_id'] for order in orders]

    #         eco_stock = EcoStock.objects.filter(item_code__in=leaf_item_codes,).values('item_code').annotate(
    #             in_stk=Case(
    #                 When(type='StockInHand', then=Sum('quantity')),
    #                 default=Value(0),
    #                 output_field=IntegerField(),
    #             ),
    #             in_transit=Case(
    #                 When(type__in=['StockInQC', 'StockInTransit'], then=Sum('quantity')),
    #                 default=Value(0),
    #                 output_field=IntegerField(),
    #             )
    #         )

    #         pending_po = PendingOrder.objects.filter(item_code__in = leaf_item_codes, type__in = 'Pending_PO' ).values('item_code', 'type', 'order_qty')

    #         for stock in eco_stock:
    #             stock['ppo'] = 0
    #             if pending_po:
    #                 for ppo in pending_po:
    #                     if stock['item_code'] == ppo['item_code']:
    #                         stock['ppo'] = ppo['order_qty']

    #         # Fetch data from BatchwiseComponentAllocation records based on orders and leaf nodes
    #         batchwise_component_allocations = BatchwiseComponentAllocation.objects.filter(
    #             order_id__in=order_id_list,
    #             line_item__in=line_id_list,
    #             item_code__in=leaf_item_codes
    #         ).values('order_id', 'line_item', 'item_code','order_remaining')
    #         logger.info("Fetched Batchwise Component Allocations data")

    #          # Prepare allocation summary
    #         allocation_summary = defaultdict(lambda: {
    #             "nooi": 0,
    #             "rmr": 0,
    #             "colors": defaultdict(int)
    #         })
    #         color_mapping = get_color_mapping()
    #         logger.info("Defined color mapping dictionary")

    #         for allocation in batchwise_component_allocations:
    #             item_code = allocation['item_code']
    #             order_remaining = allocation['order_remaining']
    #             order_id = allocation['order_id']
    #             line_item = allocation['line_item']
    #             color = order_color_map.get((order_id, line_item), None)

    #             allocation_summary[item_code]["nooi"] += 1
    #             allocation_summary[item_code]["rmr"] += order_remaining

    #             for color_name in color_mapping:
    #                 if color_mapping[color_name] not in allocation_summary[item_code]["colors"]:
    #                     allocation_summary[item_code]["colors"][color_mapping[color_name]] = 0
    #             #Fetch color based on item_code 
    #             if color:
    #                 allocation_summary[item_code]["colors"][color] += 1

    #         # Define a mapping dictionary for colors
            

    #         # Create the response data
    #         data = []
    #         for item_code, summary in allocation_summary.items():
    #             description = item_master_map.get(item_code)

    #             #Calculate color percentage for colors 
    #             total_orders = summary["nooi"]
    #             color_percentages = {color_mapping.get(color, color):round((count / total_orders) * 100, 2) for color, count in summary["colors"].items()}

    #             data.append({
    #                 "cp": [color_percentages],
    #                 "rmc": item_code,
    #                 "rmd": description if description else '',
    #                 "nooi": summary["nooi"],
    #                 "rmr": summary["rmr"] if summary["rmr"] else 0, 
    #                 "msrm": summary["rmr"],
    #                 "rd": release_date,
    #                 "net_r": 0,
    #                 "rmh": 0,
    #                 "rmt": 0,
    #                 "ppo": 0
    #             })
    #         data.sort(key=sort_color_priority)
    #         for rm in data:
    #             for stock in eco_stock:
    #                 if rm['rmc'] == stock['item_code']:
    #                     rm["rmh"] = stock['in_stk']
    #                     rm["rmt"] = stock['in_transit']
    #                     rm["ppo"] = stock['ppo']
    #         logger.info("merged additional attributes in data")

    #         for rm in data:
    #             rm['net_r'] = rm['rmr'] - rm['rmh'] - rm['ppo']
    #         logger.info("net requirement attribute is updated data")

    #         # Sort the data based on "rmc": item_code in alphabetical order
    #         # data.sort(key=lambda x: sort_key(x["rmc"]))

    #         if export_param:
    #             if report_name and headers:
    #                 return ExcelExportData(data,report_name,headers)
    #             else:
    #                 return api_response(msg=f'report name or header is not provided', status_code=status.HTTP_400_BAD_REQUEST)

    #         paginator = CustomPagination()
    #         paginated_response_data = paginator.paginate_queryset(data, request)

    #         logger.info("Prepared response data successfully")
    #         return paginator.get_paginated_response(paginated_response_data, msg="Data fetched successfully", status_code=status.HTTP_200_OK)
    #     except Exception as e:
    #         logger.error(f"Exception occurred: {str(e)}")
    #         return api_response(error=f"Object does not exist: {str(e)}", status_code=status.HTTP_400_BAD_REQUEST)


# Get material requirement data for release date only      
class GetMaterialRequirementDayWiseDataView(APIView):
    pagination_class = CustomPagination

    @swagger_auto_schema(
        manual_parameters=[
            openapi.Parameter(
                'releaseDate',
                openapi.IN_QUERY,
                description="Pass the release date",
                type=openapi.TYPE_STRING,
                
            ),
            openapi.Parameter(
                'export', 
                openapi.IN_QUERY, 
                type=openapi.TYPE_INTEGER, 
                description='Excel export parameters'
            ), 
            openapi.Parameter(
                'report_name', 
                openapi.IN_QUERY, 
                type=openapi.TYPE_STRING, 
                description='report name parameter'
            ),
        ],
        responses={200: 'Success', 404: 'Not Found'}
    )

    def get(self, request): 
        return self.materialRequirementDayWiseData(request) 

    def put(self,request): 
        return self.materialRequirementDayWiseData(request,method = 'PUT') 

    def materialRequirementDayWiseData(self, request, format=None, method = 'GET'):
        try:
            headers = None
            if method == 'PUT':
                filter_data = request.data
                headers = filter_data.get('headers',{}) if filter_data else None
            else:
                filter_data = None

            export = request.GET.get('export')
            export_param = bool(int(export)) if export else None
            report_name = request.GET.get('report_name')

            release_date = request.GET.get('releaseDate')
            logger.info(f"Received GET request with releaseDate: {release_date}")
            data = request.data
            if not release_date:
                logger.error("releaseDate parameter is required")
                return api_response(error="releaseDate parameter is required", status_code=status.HTTP_400_BAD_REQUEST)
            product_permissions,location_permissions,is_admin = GetUserDetails(data)
            logger.info('Permission data is fetched from the payload')
            # from ccr_id field all are required for filter api
            orders = OrderData.objects.filter(planned_release_date = release_date).values('order_id', 'line_id', 'color', 'planned_release_date',
                'ccr__ccr_id', 'customer__cust_code', 'customer__cust_name', 'plant__plant_name', 'item__item_description',
                'dept__dept_id', 'order_value', 'vf_order_type', 'item__item_code')
            orders = DataPermissionFilterForOrderData(orders,product_permissions,location_permissions,is_admin)
            logger.info('Filtered the order data based on the permissions of the user')

            order_color_map = {(order['order_id'], order['line_id']): order['color'] for order in orders}
            logger.info("Fetched no of orders")

            if filter_data:
                orders = filter_order_data_by_params(orders, filter_data)

            # Call the common function to fetch leaf nodes (RM present at leaf node)
            leaf_item_codes = fetch_leaf_nodes()

            # Fetch ItemMaster descriptions
            item_master_map = {item.item_code: item.item_description for item in ItemMaster.objects.filter(item_code__in=leaf_item_codes)}
            logger.info("Fetched ItemMaster descriptions")

            order_id_list = [order['order_id'] for order in orders]
            line_id_list = [order['line_id'] for order in orders]

            eco_stock = EcoStock.objects.filter(item_code__in=leaf_item_codes,).values('item_code').annotate(
                in_stk=Case(
                    When(type='StockInHand', then='quantity'),
                    default=Value(0),
                    output_field=IntegerField(),
                ),
                in_transit=Case(
                    When(type__in=['StockInQC', 'StockInTransit'], then=Sum('quantity')),
                    default=Value(0),
                    output_field=IntegerField(),                                                       
                )
            )

            pending_po = PendingOrder.objects.filter(item_code__in = leaf_item_codes).values('item_code', 'type', 'order_qty')

            for stock in eco_stock:
                stock['ppo'] = 0
                if pending_po:
                    for ppo in pending_po:
                        if stock['item_code'] == ppo['item_code']:
                            stock['ppo'] = ppo['order_qty']

            # Fetch data from BatchwiseComponentAllocation records based on orders and leaf nodes
            batchwise_component_allocations = BatchwiseComponentAllocation.objects.filter(
                order_id__in=order_id_list,
                line_item__in=line_id_list,
                item_code__in=leaf_item_codes
            ).values('order_id', 'line_item', 'item_code','order_remaining')
            logger.info("Fetched Batchwise Component Allocations data")
            
            color_mapping = get_color_mapping()
            logger.info("Defined color mapping dictionary")

             # Prepare allocation summary
            allocation_summary = defaultdict(lambda: {
                "nooi": 0,
                "rmr": 0,
                "colors": defaultdict(int)
            })

            for allocation in batchwise_component_allocations:
                item_code = allocation['item_code']
                order_remaining = allocation['order_remaining']
                order_id = allocation['order_id']
                line_item = allocation['line_item']
                color = order_color_map.get((order_id, line_item), None)

                allocation_summary[item_code]["nooi"] += 1
                allocation_summary[item_code]["rmr"] += order_remaining

                for color_name in color_mapping:
                    if color_mapping[color_name] not in allocation_summary[item_code]["colors"]:
                        allocation_summary[item_code]["colors"][color_mapping[color_name]] = 0
                #Fetch color based on item_code 
                if color:
                    allocation_summary[item_code]["colors"][color] += 1

            # Define a mapping dictionary for colors
            # Create the response data
            data = []
            for item_code, summary in allocation_summary.items():
                description = item_master_map.get(item_code)

                #Calculate color percentage for colors 
                total_orders = summary["nooi"]
                color_percentages = {color_mapping.get(color, color):round((count / total_orders) * 100, 2) for color, count in summary["colors"].items()}

                data.append({
                    "cp": [color_percentages],
                    "rmc": item_code,
                    "rmd": description if description else '',
                    "nooi": summary["nooi"],
                    "rmr": summary["rmr"],
                    "msrm": summary["rmr"],
                    "rd": release_date,
                    "net_r": 0,
                    "rmh": 0,
                    "rmt": 0,
                    "ppo": 0
                })
            data.sort(key=sort_color_priority)   #this is required to be discussed again
            for rm in data:
                for stock in eco_stock:
                    if rm['rmc'] == stock['item_code']:
                        rm["rmh"] = stock['in_stk']
                        rm["rmt"] = stock['in_transit']
                        rm["ppo"] = stock['ppo']

            for rm in data:
                rm['net_r'] = rm['rmr'] - rm['rmh'] - rm['ppo']

            # Sort the data based on "rmc": item_code in alphabetical order
            # data.sort(key=lambda x: sort_key(x["rmc"]))

            if export_param:
                if report_name and headers:
                    return ExcelExportData(data, report_name, eReportName.materialRequirement.value, headers)
                else:
                    return api_response(msg=f'report name or header is not provided', status_code=status.HTTP_400_BAD_REQUEST)

            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(data, request)

            logger.info("Prepared response data successfully")
            return paginator.get_paginated_response(paginated_response_data, msg="Data fetched successfully", status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred: {str(e)}")
            return api_response(error=f"Object does not exist: {str(e)}", status_code=status.HTTP_400_BAD_REQUEST)

#GET API for RM/PM coverage 
class GetProdDataForRMPMCoverageView(APIView):
    pagination_class = CustomPagination

    def aggregateDataByWeek(self, week_data_dict, combined_data, week_number):
        if combined_data['soh'] == combined_data['rm_qty']:
            week_data_dict[week_number]['total_soh'] +=1 
        elif combined_data['sit']>0 and combined_data['po'] == 0 and combined_data['or'] == 0:
            week_data_dict[week_number]['total_sit'] +=1
        elif combined_data['po']>0 and combined_data['or'] == 0:
            week_data_dict[week_number]['total_po'] +=1 
        else:
            week_data_dict[week_number]['total_or'] +=1

    @swagger_auto_schema(
        operation_description='Get RMPM orderwise coverage',
        manual_parameters=[
            openapi.Parameter('graphflag',openapi.IN_QUERY,description='Flag for fetching graph data',type=openapi.TYPE_INTEGER),
            openapi.Parameter('export', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Excel export parameters'), 
            openapi.Parameter('report_name', openapi.IN_QUERY, type=openapi.TYPE_STRING, description='report name parameter'),
        ],
         responses={
            200: openapi.Response(description="Successful response"),
            404: openapi.Response(description="No data Found"),
            400: openapi.Response(description="Bad Request"),
        }
    )
    def get(self,request):
        return self.getrmpmcoveragedata(request)
    
    def put(self,request):
        return self.getrmpmcoveragedata(request,method = 'PUT')
    
    def getrmpmcoveragedata(self, request,method = 'GET'):
        try:
            graphflag =request.GET.get('graphflag')
            graph_data_param = bool(int(graphflag)) if graphflag is not None else False
            filter_data = request.data
            export = request.GET.get('export')
            report_name = request.GET.get('report_name')
            export_param = bool(int(export)) if export is not None else False
            headers =  filter_data.get('headers',{}) if filter_data else None
            ninety_days_from_today = date.today() + timedelta(days=90)
            product_permissions,location_permissions,is_admin = GetUserDetails(filter_data)
            logger.info('Permission data is fetched from the payload')

            orders = OrderData.objects.filter(is_rm_released = False,planned_release_date__lte = ninety_days_from_today).values('order_id','color', 'due_date', 'bpp', 'customer__cust_code',
            'customer__cust_name','planned_release_date','plant','plant__plant_name','ccr__ccr_id','ccr__ccr_name','ccr__ccr_name','order_value','dept__dept_id','dept__dept_name',
            'ccr__ccr_group__ccr_group_id','ccr__ccr_group__ccr_group_name','ccr__ccr_group__ccr_group_code','item','item__item_code','item__item_description','line_id','total_qty').order_by('-bpp')
            logger.info('Orders fetched from the orderData')
            
            orders = DataPermissionFilterForOrderData(orders,product_permissions,location_permissions,is_admin)
            logger.info('Filtered the order data based on the permissions of the user')

            #Applying filters to the orderData
            orders = filter_order_data_by_params(orders,filter_data)

            order_ids = [order['order_id'] for order in orders]
            item_codes = [ord['item'] for ord in orders]


            item_batch_size_map = get_item_batchsize(item_codes)
            #fetching the leaf nodes using common fucntions
            component_item_codes = fetch_leaf_nodes()
            logger.info("Fetched projection orders")
            
            #Getting the RM quanitity from Batchwise Allocation
            batchwise_component_allocations = BatchwiseComponentAllocation.objects.filter(
                    order_id__in=order_ids,
                    line_item__in=[po['line_id'] for po in orders]
            ).values('order_id', 'line_item', 'item_code', 'order_qty','order_remaining','simulated_qty','stock_on_hand','stock_in_qc','stock_in_transit','parent_code','plant_code','open_po')
            batchwise_data_fk = {(fk['order_id'],fk['item_code']) : fk for fk in batchwise_component_allocations}

            
            bom_details = BOMDetail.objects.filter(component_item_code__in=item_codes).values(
                'component_item_code', 'bom_srl_no__parent_item_code', 'component_qty'
            )

            bom_details_dict = {}
            for data in bom_details:
                key = (data['component_item_code'],data['bom_srl_no__parent_item_code'])
                bom_details_dict[key] = data['component_qty']
            logger.info("Fetched BOMDetail data")

            # calculating the RMs for the each order and line item
            rm_allocation = {}
            allocated_dict = {}
            for items in batchwise_component_allocations:
                rm_keys = (items["order_id"],items["line_item"])
                if items["item_code"] in component_item_codes:
                    if rm_keys not in rm_allocation:
                        rm_allocation[rm_keys] = []
                        allocated_dict[rm_keys] = {
                        'total_qt': 0,
                        'total_soh': 0,
                        'total_sit': 0,
                        'total_or': 0,
                        'total_po': 0,
                    }
                    rm_allocation[rm_keys].append(
                            {
                                "rmc" : items['item_code'],
                                "oq" : items['order_qty'],
                                "soh" : items['stock_on_hand'],
                                "sit" : items['stock_in_qc'] + items['stock_in_transit'],
                                "po" : items['open_po'],
                                "or" : items['order_remaining'],
                                'rmto' : items['stock_in_qc'] + items['stock_in_transit'] + items['stock_on_hand'] 
                            }
                    )
                    allocated_dict[rm_keys]['total_qt'] += items['order_qty']
                    allocated_dict[rm_keys]['total_soh'] += items['stock_on_hand']
                    allocated_dict[rm_keys]['total_sit'] += items['stock_in_transit'] + items['stock_in_qc']
                    allocated_dict[rm_keys]['total_or'] += items['order_remaining']
                    allocated_dict[rm_keys]['total_po'] += items['open_po']
                    
            data = []
            for order in orders:
                order_id = order['order_id']
                rm_data_key = (order_id,order['line_id'])
                rm_data = rm_allocation.get(rm_data_key)
                if not rm_data:
                    continue
                combined_data = {
                    "oid" : order["order_id"],
                    "lid" : order['line_id'],
                    "ic" : order['item'],
                    "id" : order['item__item_description'],
                    "dd" : order["due_date"],
                    "rd" : order["planned_release_date"],
                    "oq" : order['total_qty'],
                    "bs" : 0,
                    "fk" : 0,
                    "cc" : order['customer__cust_code'],
                    "cn" : order['customer__cust_name'],
                    "bpp" : order["bpp"],
                    "clr" : order["color"],
                    "pid" : order['plant'],
                    "pnm" : order['plant__plant_name'],
                    "ccrid" :  order['ccr__ccr_id'],
                    "ccrname" : order['ccr__ccr_name'],
                    "ccrgrnm" : order['ccr__ccr_group__ccr_group_name'],
                    "ccrgrid":order['ccr__ccr_group__ccr_group_id'],
                    "soh" : 0,
                    "sit" : 0,
                    "po" : 0,
                    "or" : 0,
                    "rm_qty": 0

                }
                data.append(combined_data)
            for combined_data in data:
                order_id = combined_data['oid']
                rm_data_key = (order_id,combined_data['lid'])
                rm_data = rm_allocation.get(rm_data_key)

                allocation_data = allocated_dict.get(rm_data_key)
                adjusted_rmall_values = [(child['rmto'],child['rmc'],child['oq']) for child in rm_data]

                bsize,min_rm,rm_qty =  min(adjusted_rmall_values,key = lambda x:x[0]) if adjusted_rmall_values else (0,0,0)
                parent_code = next((allocation['parent_code'] for allocation in batchwise_component_allocations if allocation['item_code'] == min_rm and allocation['order_id'] == order_id), None)

                component_qty = bom_details_dict.get((min_rm,parent_code))
                #calculating the minimum batchsize in the rm

                batch_size = round((rm_qty / combined_data['oq']) * bsize,2) if combined_data['oq']!=0 and combined_data['oq'] is not None else 0
            
                combined_data['bs'] = item_batch_size_map.get(combined_data['ic'],1)
                combined_data['soh'] = allocation_data['total_soh']
                combined_data['sit'] = allocation_data['total_sit']
                combined_data['po'] = allocation_data['total_po']
                combined_data['or'] = allocation_data['total_or']
                combined_data['rm_qty'] = allocation_data['total_qt']

                fka_val = round(((allocation_data['total_soh'] + allocation_data['total_sit']) / allocation_data['total_qt'] ) * combined_data['oq'],0) if combined_data['oq'] else 0

                #calculating the full kit availability percentage
                if combined_data['oq'] != 0 and combined_data['oq'] is not None:
                    fka_percentage = (fka_val / combined_data['oq'])*100
                else:
                    fka_percentage = 0
                combined_data['fk'] = round(fka_percentage,2)
            
            if graph_data_param:
                # Aggregate data by week
                weekly_data = []
                start_date = date.today()
                end_date = ninety_days_from_today
                num_days = (end_date - start_date).days
                week_number_start_range = -1

                # Initialize a defaultdict to hold weekly data
                week_data_dict = defaultdict(lambda: {
                    'total_soh': 0,
                    'total_sit': 0,
                    'total_po': 0,
                    'total_or': 0,
                })

                # Iterate over the combined data once and aggregate it by week
                for combined_data in data:
                    week_number = (combined_data['rd'] - start_date).days // 7
                    if start_date <= combined_data['rd'] <= end_date:
                        self.aggregateDataByWeek(week_data_dict, combined_data, week_number)
                    elif week_number < 0:
                        self.aggregateDataByWeek(week_data_dict, combined_data, week_number_start_range)

                # Convert the aggregated week data into a list of dictionaries
                current_week_start = None
                current_week_end = None
                week_start_date = None
                week_end_date = ''
                past_orders = 'Orders With Release Date In Past'
                for week_number in range(week_number_start_range, (num_days // 7) + 1):
                    if week_number == week_number_start_range:
                        week_start_date = past_orders
                    else :
                        current_week_start = start_date + timedelta(days=week_number * 7)
                        current_week_end = current_week_start + timedelta(days=6)
                        week_start_date = (current_week_start - start_date).days
                        week_end_date = (current_week_end - start_date).days
                    week_data = {
                        'start_date': week_start_date,
                        'end_date': week_end_date,
                        'total_soh': week_data_dict[week_number]['total_soh'],
                        'total_sit': week_data_dict[week_number]['total_sit'],
                        'total_po': week_data_dict[week_number]['total_po'],
                        'shortage': week_data_dict[week_number]['total_or'],
                    }
                    weekly_data.append(week_data)
                return api_response(data=weekly_data, msg="Graph data fetched successfully", status_code=status.HTTP_200_OK)

            if export_param and (not graph_data_param):
                return ExcelExportData(data, report_name , eReportName.RMPMOrderWiseCoverage.value, headers)
            paginator = CustomPagination()
            paginated_response_data = paginator.paginate_queryset(data, request)
            logger.info("Returning the paginated response")
            return paginator.get_paginated_response(paginated_response_data, msg='Fetched order wise coverage data', status_code=status.HTTP_200_OK)
        except Exception as e: 
            logger.error(f"Exception occurred: {str(e)}")
            return api_response(error=f"Object does not exist: {str(e)}", status_code=status.HTTP_400_BAD_REQUEST)

#Get RM/PM MTO Buffer Trend API
class GetRMPMBufferTrendMTOMTAView(APIView):
    def get(self,request):
        return self.get_rm_pm_buffer_trend(request)
    
    def put(self,request):
        return self.get_rm_pm_buffer_trend(request,method = 'PUT')

    def get_rm_pm_buffer_trend(self,request , method = 'GET'):
        default_horizon = HorizonEnum.default_horizon.value
        try:
            filter_data = request.data
            ninety_days_back_date = date.today() - timedelta(days=default_horizon)
            run_dates = OrderHistory.objects.filter(run_date__gte = ninety_days_back_date).values()
            logger.info("Order History fetched forprevious 90 days in GetRmPmBufferTrendMTOView")
            if filter_data:
                run_dates = filter_order_history_data_by_params(run_dates,filter_data)
                logger.info("Filtered the order history based on the filter data provided in GetRmPmBufferTrendMTOView")
                
            grouped_data = {}
            run_dates = run_dates.values('run_date','color','vf_order_type').annotate(color_count = Count('id')).order_by('run_date')
            #color mapping for storing the color initiales in the response data
            color_mapping = {'Black' : 'B','Blue': 'Bl','White':'W','Yellow':'Y','Red' : 'R','Green':'G'}
            for entry in run_dates:
                run_date = entry['run_date']
                #conversion of date into standard format
                run_date_str = run_date.isoformat()
                color = entry['color']
                color  = color.capitalize()
                color = color_mapping.get(color)
                if entry['vf_order_type'] not in grouped_data:
                    grouped_data[entry['vf_order_type']] = {}
                if run_date_str not in grouped_data[entry['vf_order_type']]:
                    grouped_data[entry['vf_order_type']][run_date_str] = {}
                count = entry['color_count']
                grouped_data[entry['vf_order_type']][run_date_str][color] = count
            return api_response(data = grouped_data,msg='Data fetched successfully for GetRmPmBufferTrendMTOView',status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred in GetRmPmBufferTrendMTOView: {str(e)}")
            return api_response(error=f"Failed due to the exception {str(e)}",status_code=status.HTTP_400_BAD_REQUEST)

#Get Expiditing RM supplier Data API
class ExpiditingRMAndSupplierView(APIView):
    @swagger_auto_schema(
        manual_parameters=[
            openapi.Parameter(
                'rm_horizon',
                openapi.IN_QUERY,
                description="Pass the horizon for collecting orders",
                type=openapi.TYPE_STRING,
            ),
            openapi.Parameter(
                'supplier_horizon',
                openapi.IN_QUERY,
                description="pass the horizon for collecting suuplier data",
                type=openapi.TYPE_STRING,  # Change type as necessary
             ),
             
        ],
    
        responses= { 200 : 'Success' , 400 : 'Not Found'}
    )   
    def get(self,request):
        return self.getexpiditingrmsupplierdata(request)
    
    def put(self,request):
        return self.getexpiditingrmsupplierdata(request,method = 'PUT')

    def getexpiditingrmsupplierdata(self,request,method='GET'):    
        try:
            rm_horizon = 14
            sup_horizon = 14
            rmCount = 10
            maxAllowedHorizon = 90
            rm_flag = False
            supp_flag = False
            filter_data = request.data
            if request.GET.get('rm_horizon') is not None:
                rm_horizon = request.GET.get('rm_horizon')
                rm_flag = True
            if request.GET.get('supplier_horizon') is not None:
                sup_horizon = request.GET.get('supplier_horizon')
                supp_flag = True
            if int(rm_horizon)>maxAllowedHorizon or int(sup_horizon)>maxAllowedHorizon:
                    return api_response(msg="Data beyond 90 days cannot be shown",status_code=status.HTTP_400_BAD_REQUEST)

            horizon_date = date.today() + timedelta(days=int(rm_horizon if rm_flag else sup_horizon))
            product_permissions,location_permissions,is_admin = GetUserDetails(filter_data)   
            logger.info('Permission data is fetched from the payload')

            orders = OrderData.objects.filter(planned_release_date__lte = horizon_date,planned_release_date__gte = date.today(),is_rm_released = False).values('order_id','item','line_id','ccr__ccr_id',
            'customer__cust_code','customer__cust_name','plant__plant_name','item__item_description',
            'dept__dept_id','order_value','vf_order_type','item__item_code') 
            logger.info('Order data is fetched from the order data model')
            
            orders = DataPermissionFilterForOrderData(orders,product_permissions,location_permissions,is_admin)
            logger.info('Filtered the order data based on the permissions of the user')

            #Applying filter for orders
            orders = filter_order_data_by_params(orders,filter_data)

            order_item_codes = [order['item'] for order in orders]
            order_ids = [order['order_id'] for order in orders]
            component_item_codes = fetch_leaf_nodes()
            batchwise_component = BatchwiseComponentAllocation.objects.filter(order_id__in = order_ids,item_code__in = component_item_codes).values(
                'order_id','line_item','item_code','order_remaining')  
            logger.info('Batchwise component data is fetched based on the leaf nodes and order count in ExpiditingRmSupplierView')

            item_codes_for_desc = [batch['item_code'] for batch in batchwise_component]
            item_desc = ItemMaster.objects.filter(item_code__in = item_codes_for_desc).values('item_code','item_description')
            logger.info('Fetched the Item description form itemmaster')

            supplier_name = ItemSupplierMapping.objects.filter(item__in = item_codes_for_desc).prefetch_related('supplier').values('item','supplier__supplier_name')
            logger.info('Supplier data is fetched from the item supplier mapping')

            supplier_map = {supplier['item']: supplier['supplier__supplier_name'] for supplier in supplier_name}
            item_desc_map = {item['item_code'] : item['item_description'] for item in item_desc}
            rm_count_dict = defaultdict(int)
            unique_entries = set()

            for component in batchwise_component:
                entry = (component['order_id'], component['line_item'], component['item_code'])
                if entry not in unique_entries and component['order_remaining']>0:
                    unique_entries.add(entry)
                    rm_count_dict[component['item_code']] += 1
            sorted_item_code_dict = dict(sorted(rm_count_dict.items(), key=lambda item: item[1], reverse=True)) 
            report_config = ReportConfiguration.objects.get(report_name='ExpiditingRmView')
            logger.info('Custom data for the ExpiditingRmView is fetched in the ExpiditingRmSupplierView')

            if report_config.start:
                rmCount = int(report_config.start)
            if rmCount > len(sorted_item_code_dict):
                rmCount = len(sorted_item_code_dict)
            rm_order_count_dict = dict(list(sorted_item_code_dict.items())[:rmCount])
            response_data = {}
            response_data['rm'] = []
            response_data['supplier'] = {}
            supplier_data = {}
            for rm,value in rm_order_count_dict.items():
                rmdesc = item_desc_map.get(rm)
                data_rm = {
                    'rn' : rm,
                    'rc' : value,
                    'rd' : rmdesc
                }
                supplier = supplier_map.get(rm, None)
                if supplier is not None:
                    if supplier not in supplier_data:
                        supplier_data[supplier] = []
                    supplier_data[supplier].append({
                        rm: value
                    })
                suppliers = {}
                for supplier, items in supplier_data.items():
                    suppliers[supplier] = {list(item.keys())[0]: list(item.values())[0] for item in items}
                response_data.get('rm').append(data_rm)
                response_data['supplier'] = suppliers
            if not rm_flag and supp_flag:
                response_data.pop('rm',None)
            elif not supp_flag and rm_flag:
                response_data.pop('supplier',None)
            return api_response(data = response_data,msg="Data fetched Successfully for the ExpiditingRmSupplierView",status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred in ExpiditingRmSupplierView: {str(e)}")
            return api_response(error=f"Failed due to the exception in ExpiditingRmSupplierView {str(e)}",status_code=status.HTTP_400_BAD_REQUEST)

# Post API for Procurement Simulation
class ProcurementSimulationView(APIView):
    
    @swagger_auto_schema(
        operation_description="Perform Procurement Simulation",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                'username': openapi.Schema(type=openapi.TYPE_STRING, description='Username'),
                'stock': openapi.Schema(
                    type=openapi.TYPE_ARRAY,
                    items=openapi.Schema(
                        type=openapi.TYPE_OBJECT,
                        properties={
                            'ic': openapi.Schema(type=openapi.TYPE_STRING, description='Item Code'),
                            'as': openapi.Schema(type=openapi.TYPE_NUMBER, description='Additional Stock')
                        },
                        required=['ic', 'as']
                    )
                )
            }
        ),
        responses={
            200: openapi.Response(description='Performed Procurement Simulation successfully'),
            400: openapi.Response(description='Records were not found')
        }
    )
    def post(self, request, *args, **kwargs):
        data = request.data
        try:
            stocks = data.get('stock', [])
            username = data.get('username')

            #Save username and today's date to simulation history
            simulation_history = SimulationHistory(
                run_date=date.today(),
                username=username
            )
            simulation_history.save()
            logger.info('Added simulation history')

            # Delete all existing records in Additional Stock table
            AdditionalStock.objects.all().delete()
            
            #Save all input data to additional stock model
            additional_stocks = [
                AdditionalStock(item_code=order['ic'], additional_stock=order['as'])
                for order in stocks
            ]
            AdditionalStock.objects.bulk_create(additional_stocks)
            logger.info('Added additional stocks')

            # Call the common function to fetch leaf nodes
            leaf_item_codes = fetch_leaf_nodes()

            # Get all unique item codes from input stocks
            input_item_codes = set(order['ic'] for order in stocks)

            # Check if item codes are present in leaf_item_codes
            valid_item_codes = input_item_codes.intersection(leaf_item_codes)

            # Fetch records from BatchwiseComponentAllocation table based on valid item codes
            batchwise_components = []
            unique_order_line_items = []
            if valid_item_codes:
                batchwise_components = BatchwiseProductionComponentAllocation.objects.filter(
                    Q(item_code__in=valid_item_codes)
                )

                # Convert queryset to list of dictionaries for all values
                batchwise_components = list(batchwise_components.values())

                # Extract unique order_id and line_item pairs
                order_line_set = set((comp['order_id'], comp['line_item']) for comp in batchwise_components)
                unique_order_line_items = [{'order_id': oid, 'line_item': li} for oid, li in order_line_set]

            logger.info('Fetched records from Batchwise Production Component Allocation Table')

            # Filter OrderData based on unique_order_line_items
            matching_orders = OrderData.objects.filter(
                Q(order_id__in=[item['order_id'] for item in unique_order_line_items]) & 
                Q(line_id__in=[item['line_item'] for item in unique_order_line_items])
            ).values('order_id', 'line_id', 'item', 'total_qty', 'bpp', 'vf_order_type', 'wh_code')
            
            logger.info('Fetched Orders data records')

            # Logic to calculate priority of orders
            updated_records = []

            # Fetch all SimulationConfiguration objects
            all_configurations = list(SimulationConfiguration.objects.all())

            # Create separate lists for MTA and MTO orders
            mta_orders = [order for order in matching_orders if order['vf_order_type'] == 'MTA']
            mto_orders = [order for order in matching_orders if order['vf_order_type'] == 'MTO']

            # Fetch all relevant MTA stock data in a single query
            mta_stock_data = MTAStockGITData.objects.filter(
                sku_code__in=[order['item'] for order in mta_orders],
                wh_code__in=[order['wh_code'] for order in mta_orders]
            ).values('sku_code', 'wh_code', 'virtual_norm', 'norm', 'cbr_days', 'dispatch_color')
            logger.info('Fetched MTA Stock data records')

            mta_stock_dict = defaultdict(list)
            for stock in mta_stock_data:
                mta_stock_dict[(stock['sku_code'], stock['wh_code'])].append(stock)

            # Iterate over MTA orders to apply configurations
            for mta_order in mta_orders:
                mta_stock_orders = mta_stock_dict[(mta_order['item'], mta_order['wh_code'])]

                # Iterate over mta_stock_orders and apply configurations
                for mta_stock in mta_stock_orders:
                    cbr = mta_stock.get('cbr_days')
                    virnorm = mta_stock.get('virtual_norm')
                    norm = mta_stock.get('norm')
                    dc = mta_stock.get('dispatch_color')

                    # Filter configurations for MTA order type
                    applicable_configurations = [config for config in all_configurations if config.vf_ordertype == "MTA"]

                    # Apply Norm Calculation filter
                    if virnorm is not None and norm is not None:
                        if virnorm > norm:
                            applicable_configurations = [config for config in applicable_configurations if config.norm_calc == 'VNgrN']
                        elif virnorm == norm:
                            applicable_configurations = [config for config in applicable_configurations if config.norm_calc == 'VNeqN']

                    # Apply CBR filter
                    if cbr is not None:
                        applicable_configurations = [
                            config for config in applicable_configurations
                            if (config.cbr_min is None or config.cbr_min <= cbr) and
                            (config.cbr_max is None or config.cbr_max > cbr)
                        ]

                    # Apply Dispatch Color filter
                    if dc is not None:
                        applicable_configurations = [config for config in applicable_configurations if dc.lower() in config.dispatch_color.lower()]

                    # Check if any configurations match the criteria
                    if applicable_configurations:
                        priority_value = applicable_configurations[0].priority
                        mta_order['priority'] = priority_value
                        updated_records.append(mta_order)
                        break

            logger.info('Calculated priority of each order')

            # Iterate over MTO orders to apply configurations
            for mto_order in mto_orders:
                bpp = mto_order.get('bpp')

                # Filter configurations for MTO order type
                applicable_configurations = [config for config in all_configurations if config.vf_ordertype == "MTO"]

                # Apply BPP filter to configurations
                if bpp is not None:
                    applicable_configurations = [
                        config for config in applicable_configurations
                        if (config.bpp_min is None or config.bpp_min <= bpp) and
                        (config.bpp_max is None or config.bpp_max > bpp)
                    ]

                # Check if any configurations match the criteria
                if applicable_configurations:
                    priority_value = applicable_configurations[0].priority
                    mto_order['priority'] = priority_value
                    updated_records.append(mto_order)

            # Sort the updated_records by priority
            updated_records.sort(key=lambda x: x['priority'])
            logger.info('Updated records based on priority')

            # Map item_code to additional_stock
            item_code_to_additional_stock = {stock['ic']: stock['as'] for stock in stocks}

            # Delete all existing records in Additional Stock table
            BatchwiseProcurementComponentAllocation.objects.all().delete()

            # Save records in BatchwiseProcurementComponentAllocation table
            allocation_records = []
            for record in updated_records:
                for component in batchwise_components:
                    if component['order_id'] == record['order_id'] and component['line_item'] == record['line_id']:
                        order_qty = component['order_qty']
                        stock_on_hand = component['stock_on_hand']
                        stock_in_qc = component['stock_in_qc']
                        stock_in_transit = component['stock_in_transit']
                        order_remaining = component['order_remaining']
                        
                        # Calculate remaining requirement
                        remaining_requirement = order_qty - stock_on_hand - stock_in_qc - stock_in_transit
                        
                        # Determine additional stock allocation
                        additional_stock_allocation = 0
                        if remaining_requirement > 0:
                            additional_stock_allocation = min(remaining_requirement, item_code_to_additional_stock.get(component['item_code'], 0))
                            item_code_to_additional_stock[component['item_code']] -= additional_stock_allocation
                            if item_code_to_additional_stock[component['item_code']] < 0:
                                item_code_to_additional_stock[component['item_code']] = 0
                        
                        # Update order_remaining
                        updated_order_remaining = order_qty - stock_on_hand - stock_in_qc - stock_in_transit - additional_stock_allocation

                        allocation = BatchwiseProcurementComponentAllocation(
                            srl_no=component['srl_no'],
                            order_id=component['order_id'],
                            line_item=component['line_item'],
                            item_code=component['item_code'],
                            plant_code=component['plant_code'],
                            parent_code=component['parent_code'],
                            bom_level=component['bom_level'],
                            order_qty=component['order_qty'],
                            stock_on_hand=component['stock_on_hand'],
                            stock_in_qc=component['stock_in_qc'],
                            stock_in_transit=component['stock_in_transit'],
                            additional_stock=additional_stock_allocation,
                            order_remaining=updated_order_remaining,
                            identifier=component['identifier'],
                            simulated_qty=component['simulated_qty'],
                            open_PO=component['open_PO'],
                            item_srl_no=component['item_srl_no']
                        )
                        allocation_records.append(allocation)

            BatchwiseProcurementComponentAllocation.objects.bulk_create(allocation_records)
            logger.info('Added records in Batchwise Procurement Component Allocation table')

            logger.info('Performed Procurement Simulation successfully')
            return api_response(msg='Performed Procurement Simulation successfully', status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f'Error occurred: {e}')

class GetDayWiseCoverageView(APIView):
    @swagger_auto_schema(
        operation_description="Retrieve Day wise coverage data",
        manual_parameters=[
            openapi.Parameter('FromDate', openapi.IN_QUERY, description="from which date data need to be collected", type=openapi.TYPE_STRING,required=True),
            openapi.Parameter('ToDate', openapi.IN_QUERY, description="to which date data need to be collected, this will be the last date of current month", type=openapi.TYPE_STRING,required=True),
            openapi.Parameter('planned_release_date', openapi.IN_QUERY, description="get orders of this planned release date", type=openapi.TYPE_STRING),
            openapi.Parameter('export', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description='Excel export parameters'), 
            openapi.Parameter('report_name', openapi.IN_QUERY, type=openapi.TYPE_STRING, description='report name parameter'),
        ],
        responses={
            200: openapi.Response(description="Successful response"),
            400: "Bad Request: Error retrieving data"
        }
    )

    def get(self,request):
        return self.getDayWiseCoverageData(request)
    
    def put(self,request):
        return self.getDayWiseCoverageData(request,method = 'PUT')
 
    def getDayWiseCoverageData(self, request, method = 'GET', format=None):
        try:
            headers = None
            if method == 'PUT':
                data = request.data
                headers = data.get('headers',{}) if data else None
            else:
                data = None 
            export = request.GET.get('export')
            export_param = bool(int(export)) if export else None
            report_name = request.GET.get('report_name')
            data_for_permission = request.data
            response_data = []
            planned_release_date = None
            from_date = None
            to_date = None
            if request.GET.get('planned_release_date'):
                planned_release_date = datetime.strptime(request.GET.get('planned_release_date'), "%Y-%m-%d").date()
 
            if request.GET.get('FromDate') and request.GET.get('ToDate'):
                from_date = datetime.strptime(request.GET.get('FromDate'), "%Y-%m-%d").date()
                to_date = datetime.strptime(request.GET.get('ToDate'), "%Y-%m-%d").date()
 
            filter_for_daywise_coverage = []
            filter_for_order_data = []
 
            if from_date and to_date:
                todays_date = datetime.now().date()
                next_day = todays_date + timedelta(days=1)
                next_day = next_day.strftime("%Y-%m-%d")
 
                if from_date < todays_date and to_date < todays_date: # past past
                    filter_for_daywise_coverage = [from_date,to_date]
                    filter_for_order_data = None
                elif from_date == todays_date and to_date > todays_date: # present future
                    filter_for_daywise_coverage = [from_date,todays_date]
                    filter_for_order_data = [next_day, to_date]
                elif from_date < todays_date and to_date == todays_date: # past-present
                    filter_for_daywise_coverage = [from_date, to_date]
                    filter_for_order_data = None
                elif from_date > todays_date and to_date > todays_date: # future-future
                    filter_for_daywise_coverage = None
                    filter_for_order_data = [from_date, to_date]
                elif from_date < todays_date and to_date > todays_date: # past-future
                    filter_for_daywise_coverage = [from_date,todays_date]
                    filter_for_order_data = [next_day, to_date]
            all_orders = {}
            order_data_orders = None
            daywise_coverage_orders = None
            daywise_coverage_orders_with_details = None
            if filter_for_daywise_coverage:
                daywise_coverage_orders = DaywiseCoverageHistory.objects.filter(planned_release_date__range=filter_for_daywise_coverage).values('order_id',
                    'line_id', 'planned_release_date', 'order_entry_date', 'customer__cust_name','customer__cust_code', 'item', 'item__item_description').annotate(total_qty=Value(50.00, output_field=DecimalField(0.00)),
                    due_date=Value(None, output_field=DateField()), color=Value(None, output_field=CharField()), kit_status = F('kit_status'), plant=Value(None, output_field=IntegerField()))
                if daywise_coverage_orders:
                    # get order related latest details from orderdata  or closedorders
                    daywise_coverage_orders_with_details = get_daywise_coverage_history_orders_details(daywise_coverage_orders)
                    logger.info("Fetched latest order details successfully")
            if filter_for_order_data:
                product_permissions,location_permissions,is_admin = GetUserDetails(data_for_permission)
                logger.info('Permission data is fetched from the payload')

                order_data_orders = OrderData.objects.filter(planned_release_date__range=filter_for_order_data).values('order_id',
                    'line_id', 'planned_release_date', 'order_entry_date', 'customer__cust_name','customer__cust_code', 'item', 'item__item_description', 'total_qty', 'due_date', 'color').annotate(kit_status=Value(None, output_field=CharField())
                    , plant = F('plant__plant_id'))
                order_data_orders = DataPermissionFilterForOrderData(order_data_orders,product_permissions,location_permissions,is_admin)
                logger.info('Filtered the order data based on the permissions of the user')
                
            if order_data_orders and daywise_coverage_orders_with_details:
                all_orders = daywise_coverage_orders_with_details.union(order_data_orders)
            elif order_data_orders and not daywise_coverage_orders_with_details:
                all_orders = order_data_orders
            else:
                all_orders = daywise_coverage_orders_with_details
 
            order_ids = []
            line_ids = []
            plant_ids = []
            leaf_nodes_of_orders = []
            if all_orders:
                order_ids = [order['order_id'] for order in all_orders]
                line_ids = [order['line_id'] for order in all_orders]
                plant_ids = [order['plant'] for order in all_orders]
                leaf_nodes_of_orders = fetch_leaf_nodes()
 
                # Fetch data from EcoStock
                eco_stock_data = EcoStock.objects.filter(
                    item_code__in=leaf_nodes_of_orders,
                    plant_code__in=plant_ids,
                    type__in=['StockInHand', 'StockInQC', 'StockInTransit']
                ).values('item_code').annotate(total_qty=Sum('quantity'))
                logger.info("Fetched EcoStock data successfully")
 
                eco_stock_of_items = {es['item_code']: es['total_qty'] for es in eco_stock_data}
           
            daywise_coverage_rm_orders = {}
            if filter_for_daywise_coverage:
                daywise_coverage_rm_orders = DaywiseCoverageRMDetails.objects.filter(order_id__in = order_ids, line_id__in = line_ids).values('order_id',
             'line_id', 'item_code', 'item_code__item_description', 'rm_req_qty', 'rm_available_qty', 'rm_allocated')
            logger.info("from day wise coverage rm data fetched successfully")
           
            rm_orders = {}
            if filter_for_order_data:
                rm_orders = BatchwiseComponentAllocation.objects.filter(order_id__in = order_ids, line_item__in = line_ids, item_code__in = leaf_nodes_of_orders).values('order_id',
             'line_item', 'item_code', 'order_qty', 'order_remaining', 'stock_on_hand', 'stock_in_qc', 'stock_in_transit')
            logger.info("from order data rm data fetched successfully")
 
            # Organize BatchwiseComponentAllocation data by order_id and line_item
            if rm_orders:
                item_codes = [rm['item_code'] for rm in rm_orders]
                itemcode_and_desc = ItemMaster.objects.filter(item_code__in = item_codes).values('item_code', 'item_description')
                logger.info("item description for item codes merged successfully")
 
            rm_details = {}
            if rm_orders:
                # fetch item description for item codes
                itemcodes_with_desc = {}
                for itemcode in itemcode_and_desc:
                    ikey = itemcode['item_code']
                    if ikey not in itemcodes_with_desc:
                        itemcodes_with_desc[ikey] = ''
                    itemcodes_with_desc[ikey] = itemcode['item_description']
 
                for rm_order in rm_orders:
                    okey = (rm_order['order_id'],rm_order['line_item'])
                    available_rm = 0
                    if okey not in rm_details:
                        rm_details[okey] = []
                    available_rm = eco_stock_of_items.get(rm_order['item_code'])
                    rm_details[okey].append({
                        "mrq": rm_order['order_qty'],
                        "rmc": rm_order['item_code'],
                        "rmd": itemcodes_with_desc.get(rm_order['item_code']),
                        "rmq": rm_order['order_qty'],
                        "rmav": available_rm,
                        "rmal": rm_order['stock_on_hand'] + rm_order['stock_in_qc'] + rm_order['stock_in_transit'],
                        "or": rm_order['order_remaining']
                        })
 
            # Organize DaywiseCoverageRMDetails data by order_id and line_id
            daywise_coverage_rm_details = {}
            if daywise_coverage_rm_orders:
                for rm_order in daywise_coverage_rm_orders:
                    okey = (rm_order['order_id'],rm_order['line_id'])
                    if okey not in daywise_coverage_rm_details:
                        daywise_coverage_rm_details[okey] = []
                    daywise_coverage_rm_details[okey].append({
                        "mrq": rm_order['rm_req_qty'],
                        "rmc": rm_order['item_code'],
                        "rmd": rm_order['item_code__item_description'],
                        "rmq": rm_order['rm_req_qty'],
                        "rmav": rm_order['rm_available_qty'] if rm_order['rm_available_qty'] else 0,
                        "rmal": rm_order['rm_allocated']
                        })
 
            # Combine rm details at one place
            all_rms = {}
            if rm_details or daywise_coverage_rm_details:
                all_rms = {**rm_details, **daywise_coverage_rm_details}
            logger.info("rm data of day wise coverage and order data merged successfully")
 
            # calculate kit status for orders
            rundatewise_orders = {}  # need global access of this variable
            if all_orders:
                for order in all_orders:
                    order_id = order["order_id"]
                    line_id = order["line_id"]
                    rm = rm_details.get((order_id, line_id), [])
 
                    # Calculate cumulative order quantities and remaining quantities
                    cum_ord_qty = sum(child['rmq'] for child in rm)
                    cum_rem_qty = sum(child['or'] for child in rm)
 
                    # Determine the value for "kit"
                    if cum_ord_qty == cum_rem_qty:
                        order_kit_status = "NK"
                    elif cum_rem_qty == 0:
                        order_kit_status = "FK"
                    else:
                        order_kit_status = "PK"
 
                    childrens = rm
                    if order_kit_status == "PK":
                        if childrens:
                            for data in childrens:
                                if data.get('or') == 0 and data.get('mrq')!=0:
                                    order_kit_status = "NK"
                    order['kit_status'] = order_kit_status if order['kit_status'] is None else order['kit_status']
                logger.info('Kit status calculate for orders successfully')
               
                # calculate run date wise orders
                for order in all_orders:
                    order_planned_release_date = order['planned_release_date'].strftime('%Y-%m-%d')
                    if order_planned_release_date not in rundatewise_orders:
                        rundatewise_orders[order_planned_release_date] = []
                    rundatewise_orders[order_planned_release_date].append({
                        'oid': order['order_id'],
                        'lid': order['line_id'],
                        'ks': order['kit_status']
                    })
            logger.info("run date wise orders kit status fetched successfully")  
 
            if rundatewise_orders:
                for date, orders in rundatewise_orders.items():
                    count_fk = 0
                    count_pk = 0
                    count_nk = 0
                    oc = 0
                    if orders:
                        oc = len(orders)
                    for order in orders:
                        ks = order.get('ks', '')
                        if ks == 'FK':
                            count_fk += 1
                        elif ks == 'PK':
                            count_pk += 1
                        elif ks == 'NK':
                            count_nk += 1
                    rundatewise_orders[date]= {
                        'oc':oc,
                        'fk':count_fk,
                        'nk':count_nk,
                        'pk':count_pk
                    }
            logger.info('rundate wise orders fetched successfully')
 
            # remove 'or' from all_rm  (after calculation of kit status)
            for key, list_of_dicts in all_rms.items():
                for dict_item in list_of_dicts:
                    dict_item.pop('or', None)
 
            # Calculate grid orders data
            grid_orders = {}
            if planned_release_date:
                if all_orders:
                    for order in all_orders:
                        grid_order_planned_release_date = order['planned_release_date'].strftime('%Y-%m-%d')
                        if grid_order_planned_release_date not in grid_orders:
                            grid_orders[grid_order_planned_release_date] = []
                        order_id = order["order_id"]
                        line_id = order["line_id"]
                        grid_orders[grid_order_planned_release_date].append({
                            'clr': order['color'],
                            'on': order['order_id'],
                            'ord': order['order_entry_date'],
                            'odd': order['due_date'],
                            'cn': order['customer__cust_name'],
                            'cc': order['customer__cust_code'],
                            'ic': order['item'],
                            'id': order['item__item_description'],
                            'oq': order['total_qty'],
                            's': order['kit_status'],
                            'children': all_rms.get((order_id,line_id), [])
                        })
            logger.info('grid orders fetched successfully')
            sorting_sequence = {"NK": 0, "PK": 1, "FK": 2}
            sorted_response_data = ''
            if export_param and grid_orders:
                if report_name and headers:
                    return ExcelExportData(grid_orders.get(planned_release_date.strftime('%Y-%m-%d')), report_name, eReportName.dayWiseCoverage.value, headers)
                else:
                    return api_response(msg=f'report name or header is not provided', status_code=status.HTTP_400_BAD_REQUEST)

            if not grid_orders:
                response_data = rundatewise_orders
                return api_response(data = response_data, msg="Data fetched Successfully for the day wise coverage",status_code=status.HTTP_200_OK)
            else:
                response_data = grid_orders.get(planned_release_date.strftime('%Y-%m-%d'))
                if response_data:
                    sorted_response_data = sorted(response_data, key=lambda x: sorting_sequence[x['s']])
                logger.info("Returning the grid records as response")
                return api_response(data = sorted_response_data, msg="Data fetched Successfully for the day wise coverage",status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Exception occurred: {str(e)}")
            return api_response(error=f"Object does not exist: {str(e)}", status_code=status.HTTP_400_BAD_REQUEST)


class ProcurementPlanningSimulationView(APIView):
    
    @swagger_auto_schema(
        operation_description="Perform Procurement Planning",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                'stock': openapi.Schema(
                    type=openapi.TYPE_ARRAY,
                    items=openapi.Schema(
                        type=openapi.TYPE_OBJECT,
                        properties={
                            'ic': openapi.Schema(type=openapi.TYPE_STRING, description='Item Code'),
                            'as': openapi.Schema(type=openapi.TYPE_NUMBER, description='Additional Stock')
                        },
                        required=['ic', 'as']
                    )
                )
            }
        ),
        responses={
            200: openapi.Response(description='Performed Procurement Planning successfully'),
            400: openapi.Response(description='Records were not found')
        }
    )
    def post(self, request, *args, **kwargs):
        data = request.data
        try:
            stocks = data.get('stock', [])
            # Fetch Allocation Configuration 
            system_type = DBRSettings.objects.get(flag="BOM_Component_Allocation_Type").value
            logger.info('Fetched value from DBR Setting table')

            # Fetch the list of all orders from Allocation Sequence table
            allocation_orders = AllocationSequence.objects.all().values('order_id','line_id','priority','sequence').order_by('priority', 'sequence')
            logger.info('Fetched orders from Allocation Sequence table')

            # Extract order_id and line_id from allocation_orders
            allocation_order_ids = allocation_orders.values_list('order_id', 'line_id')

            # if system type is FullOrderwise
            if system_type == '0':
                logger.info('system type is FullOrderwise')
                allocations_to_update = []

                # Extract item codes from stocks
                item_codes = [stock['ic'] for stock in stocks]
                stock_dict = {stock['ic']: stock['as'] for stock in stocks}

                # Fetch BatchwiseComponentAllocation records based on order_id, line_id, and item_code
                batchwise_allocations = BatchwiseComponentAllocation.objects.filter(
                    order_id__in=[order_id for order_id, _ in allocation_order_ids],
                    line_item__in=[line_id for _, line_id in allocation_order_ids],
                    item_code__in=item_codes
                ).values('id','order_id', 'line_item', 'item_code', 'order_remaining', 'simulated_qty','bom_level')
                logger.info('BatchwiseComponentAllocation records based on order_id, line_id, and item_code')

                # Reset simulated_qty to 0 for all records in batchwise_allocations
                for allocation in batchwise_allocations:
                    allocation['simulated_qty'] = 0

                # Iterate through allocation orders based on priority and sequence
                for allocation_order in allocation_orders:
                    order_id = allocation_order['order_id']
                    line_id = allocation_order['line_id']

                    # Filter the relevant batchwise allocations and sort by bom_level
                    relevant_allocations = sorted(
                        [
                            allocation for allocation in batchwise_allocations 
                            if allocation['order_id'] == order_id and allocation['line_item'] == line_id
                        ],
                        key=lambda x: x['bom_level']  # Sort by bom_level (lower levels first)
                    )
                    
                    # Process each allocation
                    for allocation in relevant_allocations:
                        item_code = allocation['item_code']
                        order_remaining = allocation['order_remaining']
                        simulated_qty = allocation['simulated_qty']
                        available_stock = stock_dict.get(item_code, 0)

                        # Calculate the required quantity to match the order_remaining
                        required_qty = order_remaining - simulated_qty

                        if available_stock >= required_qty > 0:
                            # Allocate the exact quantity needed to match order_remaining
                            allocation['simulated_qty'] += required_qty
                            stock_dict[item_code] -= required_qty

                        # Track this allocation for bulk update
                        allocations_to_update.append(
                            BatchwiseComponentAllocation(
                                id=allocation['id'],
                                simulated_qty=allocation['simulated_qty']
                            )
                        )
                        logger.info('Perform full orderwise allocation')

                # Perform a bulk update in a single transaction
                with transaction.atomic():
                    BatchwiseComponentAllocation.objects.bulk_update(allocations_to_update, ['simulated_qty'])
                    logger.info('Perform bulk updation of simulated quantity')

            # if system type is Batchwise
            else:
                logger.info('system type is Batchwise')
                order_line_filter = Q()
                order_id_line_id_set = set()

                for order_id, line_id in allocation_order_ids:
                    order_line_filter |= Q(order_id=order_id, line_id=line_id)
                    order_id_line_id_set.add((order_id, line_id))

                # Fetch OrderData where order_id and line_id match those in allocation_order_ids
                get_order_item = OrderData.objects.filter(order_line_filter).values('order_id', 'line_id', 'item_id')
                item_ids = [item['item_id'] for item in get_order_item]
                logger.info('Fetched parent irem code from OrderData based on order_id and line_id')

                # Extract item codes from stocks
                item_codes = [stock['ic'] for stock in stocks]
                stock_dict = {stock['ic']: stock['as'] for stock in stocks}

                # Extract order_ids, line_ids, and item_ids from get_order_item
                order_id_line_id_pairs = [(item['order_id'], item['line_id'], item['item_id']) for item in get_order_item]

                order_filter = Q()
                for order_id, line_id, item_id in order_id_line_id_pairs:
                    order_filter |= Q(order_id=order_id, line_item=line_id, parent_code=item_id)

                # Fetch BatchwiseComponentAllocation records based on order_id, line_id, and item_code
                batchwise_allocations = BatchwiseComponentAllocation.objects.filter(
                    order_filter,
                    item_code__in=item_codes
                ).values('id','order_id', 'line_item', 'item_code', 'order_remaining', 'simulated_qty','bom_level','item_srl_no','parent_code')
                logger.info('Fetch records based on order_id, line_id, item code and parent code')
                            
                batchwise_allocations.update(simulated_qty=0)

                #Fetch order ids and line ids whose RMs are not present in Batchwise Component Allocation table
                batchwise_allocations_set = set((allocation['order_id'], allocation['line_item']) for allocation in batchwise_allocations)
                missing_order_line_ids = order_id_line_id_set - batchwise_allocations_set

                if missing_order_line_ids:
                    logger.warning(f'Missing order_id and line_id pairs in batchwise_allocations: {missing_order_line_ids}')
                
                batch_size = MasterItemProductionBatchsize.objects.filter(item_code__in=item_ids).values('item_code', 'batch_size')
                logger.info('Fetched batch size from Master Item Production Batch size table')

                # Create a dictionary from batch_size with item_code as key and batch_size as value
                batch_size_dict = {bs['item_code']: bs['batch_size'] for bs in batch_size}

                item_srl_no_list = []

                # Fetch all BOMDetail records for the relevant item_code, bom_srl_no, and item_srl_no
                bom_details_query = Q()
                for item_code, bom_srl_no, item_srl_no in item_srl_no_list:
                    bom_details_query |= Q(
                        component_item_code=item_code,
                        bom_srl_no=bom_srl_no,
                        item_srl_no=item_srl_no
                    )

                # Perform a single query to fetch all relevant BOMDetail records
                bom_details = BOMDetail.objects.filter(bom_details_query).values(
                    'component_item_code', 'bom_srl_no', 'item_srl_no', 'component_qty'
                )
                logger.info("Fetched component qty from Bom Detail table based on bom srl no and item srl no")

                # Map the results to the component_qty_dict
                component_qty_dict = {
                    (bom_detail['component_item_code'], f"{bom_detail['bom_srl_no']}_{bom_detail['item_srl_no']}"): bom_detail['component_qty']
                    for bom_detail in bom_details
                }

                remaining_stock_dict = stock_dict.copy()
                allocations_to_update = []

                # Assign available stock ('as') to each batchwise allocation where 'item_code' matches the key in stock_dict
                for allocation_order in allocation_orders:
                    order_id = allocation_order['order_id']
                    line_id = allocation_order['line_id']
                    
                    # Filter relevant batchwise allocations for the current order and line
                    relevant_allocations = [
                        allocation for allocation in batchwise_allocations
                        if allocation['order_id'] == order_id and allocation['line_item'] == line_id
                    ]

                    alloc_batch_sizes = []
                    
                    # Process only the first allocation that matches the item_code in stock_dict
                    for allocation in relevant_allocations:
                        item_code = allocation['item_code']
                        parent_code = allocation['parent_code']
                        item_srl_no = allocation['item_srl_no']
                        available_stock = remaining_stock_dict.get(item_code, 0)

                        # Assign available stock
                        allocation['stock'] = available_stock
                        
                        # Assign batch_size
                        allocation['batch_size'] = batch_size_dict.get(parent_code)

                        # Assign component_qty based on item_code and item_srl_no
                        allocation['qty'] = component_qty_dict.get((item_code, item_srl_no), None)

                        # Calculate alloc_batch_size (stock / order_remaining)
                        order_remaining = allocation['order_remaining']
                        alloc_batch_size = round(available_stock / order_remaining, 3) if order_remaining else 0
                        allocation['alloc_batch_size'] = alloc_batch_size

                        # Append alloc_batch_size to the list
                        alloc_batch_sizes.append(alloc_batch_size)

                        logger.info("Fetched stock, batch_size, qty and alloc_batch_size")

                    # Calculate the minimum alloc_batch_size for this order_id and line_id
                    if alloc_batch_sizes:
                        min_batch_size = min(alloc_batch_sizes)
                    else:
                        min_batch_size = 0
                    logger.info("Calculated minimum alloc_batch_size")

                    # Assign min_batch_size to all relevant allocations
                    for allocation in relevant_allocations:
                        allocation['min_batch_size'] = min_batch_size
                        allocation['alloc'] = round(allocation['order_remaining'] * min_batch_size, 3)

                        # Calculate qty_producable (alloc / qty)
                        qty = allocation.get('qty', 1)
                        allocation['qty_producable'] = round(allocation['alloc'] / qty, 3) if qty else 0

                        batch_size = allocation['batch_size'] or 1
                        allocation['qty_prod_per_batch'] = (allocation['qty_producable'] // batch_size) * batch_size

                        # Calculate final_alloc by multiplying qty_prod_per_batch with qty
                        allocation['final_alloc'] = round(allocation['qty_prod_per_batch'] * qty, 3)

                        logger.info("Calculated min_batch_size, qty producable and final allocation")

                        item_code = allocation['item_code']
                        available_stock = remaining_stock_dict.get(item_code, allocation['stock'])

                        if allocation['final_alloc'] >= allocation['order_remaining']:
                            allocation['simulated_qty'] = allocation['order_remaining']
                            updated_stock = allocation['final_alloc'] - allocation['order_remaining']
                        else:
                            allocation['simulated_qty'] = allocation['final_alloc']
                            updated_stock = allocation['simulated_qty']

                        # Update the available stock in remaining_stock_dict
                        remaining_stock_dict[item_code] = available_stock - allocation['simulated_qty']

                        allocations_to_update.append(
                            BatchwiseComponentAllocation(
                                id=allocation['id'],
                                simulated_qty=allocation['simulated_qty']
                            )
                        )
                        logger.info("Updated remaining stock and simulated qty based on allocation")

                # Update allocations in bulk
                with transaction.atomic():
                    BatchwiseComponentAllocation.objects.bulk_update(allocations_to_update, ['simulated_qty'])
                    logger.info('Perform bulk updation of simulated quantity')

            return api_response(msg='Performed Procurement Planning successfully', status_code=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f'Error occurred: {e}')
            return api_response(error=f"Object does not exist: {str(e)}", status_code=status.HTTP_400_BAD_REQUEST)